"""EchoTown 附加支线服务。启动命令为 uvicorn branch_service:app。

会话保存在进程内。部署时使用单个 worker，使同一原局的
交接和角色切换访问同一份状态。ECHO_HOST_URL 指定原局
服务，ECHO_AB_ROOT 可指定正式 AB 引擎。省略 host_run 时开启独立体验。
"""

from __future__ import annotations

import asyncio
import importlib.machinery
import importlib.util
import json
import math
import os
import sys
import types
from contextlib import asynccontextmanager
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from time import monotonic
from typing import Any
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

from fastapi import Body, FastAPI, HTTPException

from timeline import Timeline
from transmission import stage_lines


ROLES = ('resident', 'teacher')
ROLE_NAMES = {'resident': '居民', 'teacher': '教师'}
TRAITS = ('A', 'R', 'T', 'D', 'C', 'E')
SAMPLE_TRAITS = {
    'resident': dict(zip(TRAITS, (0.58, 0.55, 0.49, 0.40, 0.57, 0.67))),
    'teacher': dict(zip(TRAITS, (0.51, 0.68, 0.58, 0.46, 0.72, 0.56))),
}
STAGES = (
    {'id': 'review', 'title': '档案公告', 'notice': '昨夜的检修公告仍贴在墙上。今天，档案馆把管理员的辞职文件列入待复核记录。'},
    {'id': 'seal', 'title': '九点前封存', 'notice': '档案须在九点前按规定封存。'},
    {'id': 'family', 'title': '家属求助', 'notice': '封存后，管理员的家人才听说那份辞职申请。他们想知道的，是他现在是否平安。'},
)
RULES_NOTICE = '当前由支线规则处理。'
LIVE_NOTICE = '模型已根据角色性格与已知信息选择行动。'
FALLBACK_NOTICE = '模型本轮未能给出可用行动，已按角色性格规则处理。'
HOST_LIMIT = 2 * 1024 * 1024
HOST_TIMEOUT = 4.0
AB_TIMEOUT = 22.0
MAX_ATTEMPTS_PER_ACTION = 3
MODEL_CALLS_PER_GAME = 3 * MAX_ATTEMPTS_PER_ACTION
RETRYABLE_FAILURES = {'network', 'upstream_error'}
SCENE_DELAY = 3
ACTORS = ('resident', 'teacher', 'resident')
STAGE_EVIDENCE = ('review_notice', 'seal_deadline', 'family_uncertainty')


@dataclass(frozen=True)
class Choice:
    label: str
    deltas: dict[str, float]
    record: str
    belief: str


CHOICES = (
    {
        'review_request': Choice('登记复核申请', {'A': 0.04, 'R': 0.05, 'D': 0.03},
            '已收下复核申请，并随档案移交登记。', '我提交了复核申请，可以凭回执核对移交登记。'),
        'review_record': Choice('记下公告原文', {'R': 0.07, 'C': 0.04},
            '已登记公告原文，供交接时核对。', '我记下了公告原文，当前档案状态是记录待复核。'),
    },
    {
        'seal_joint': Choice('申请双方共同保管', {'A': 0.04, 'T': 0.05, 'C': 0.03},
            '已受理共同保管申请，交接将由双方签字。', '我请求双方签字交接，共同保管这批档案。'),
        'seal_witness': Choice('申请第三方见证交接', {'R': 0.04, 'D': 0.05, 'C': 0.03},
            '已登记见证申请，值班负责人将见证交接。', '我请求值班负责人见证交接，并登记封存目录的查阅渠道。'),
        'seal_standard': Choice('按常规交接并领取回执', {'T': 0.03, 'C': 0.05},
            '已登记常规交接，封存后可凭回执核对。', '我选择按常规交接，并用回执核对封存登记。'),
    },
    {
        'family_submit': Choice('陪家属提交核对请求', {'A': 0.05, 'R': 0.04, 'E': 0.06},
            '家属的核对请求已登记。联络处将按登记权限处理。', '我陪家属提交了核对请求，后续进展以联络处登记为准。'),
        'family_contact': Choice('提供联络窗口和回执编号', {'C': 0.04, 'E': 0.04},
            '已把联络窗口和回执编号告知家属，家属可自行联系。', '我把正式联络渠道交给了家属，由他们决定何时联系。'),
    },
)

SEAL_TERMS = {
    'seal_joint': ('档案值班员与校方登记员共同保管', '经双方签核可查阅交接登记与封存目录，档案正文须待复核。'),
    'seal_witness': ('档案值班员保管，值班负责人见证', '经保管人登记可查阅封存目录，档案正文须待复核。'),
    'seal_standard': ('档案值班员保管', '可凭回执核验封存登记，档案正文限获授权的复核人员依规查阅。'),
}
FAMILY_OUTCOMES = {
    'family_submit': '家属的核对请求已登记。',
    'family_contact': '家属已收到联络窗口和回执编号。',
}

# 角色选定行动后，联络员按处置结果回应。
RESPONSES = (
    {
        'review_check_text': ('档案联络员', '请把公告原文随下一次登记一并核对。', '原文可作为核对依据。'),
        'review_check_receipt': ('档案联络员', '如需跟进，可凭登记回执向档案联络处查询。', '补充了后续查询渠道。'),
    },
    {
        'seal_check_signatures': ('交接登记员', '请核对交接登记上的保管人和签字。', '提醒核验交接签字。'),
        'seal_check_permission': ('交接登记员', '查阅时按封存登记写明的权限办理。', '提醒按登记权限查阅。'),
    },
    {
        'family_check_registration': ('社区联络员', '如果想跟进核对，可以到联络窗口登记。', '提供家属可使用的核对渠道。'),
        'family_check_privacy': ('社区联络员', '请把需要核对的信息交给登记窗口，窗口会按查阅权限处理。', '说明求助信息的递交流程。'),
    },
)

ACTION_WEIGHTS = {
    'review_request': {'A': .8, 'R': .8, 'E': .4},
    'review_record': {'D': .9, 'T': -.5, 'R': -.6},
    'seal_joint': {'A': .8, 'T': .7, 'C': .3},
    'seal_witness': {'D': .9, 'T': -.6, 'C': .5},
    'seal_standard': {'C': -.9, 'R': -.7, 'T': .4},
    'family_submit': {'A': .9, 'E': .7, 'R': .3},
    'family_contact': {'C': .7, 'A': -.4, 'E': -.6},
}
TRAIT_POLES = {
    'A': ('个人利益优先', '集体利益优先'), 'R': ('保守', '激进'),
    'T': ('怀疑', '信任'), 'D': ('感性', '理性'),
    'C': ('服从', '独立'), 'E': ('回避缓和', '直接对抗'),
}


@dataclass
class Lens:
    name: str
    char_id: str
    traits: dict[str, float]
    scale: float = 1.0
    beliefs: dict[str, str] = field(default_factory=dict)
    belief_metadata: dict[str, dict[str, Any]] = field(default_factory=dict)
    own_choices: list[dict[str, str]] = field(default_factory=list)


@dataclass
class Game:
    lenses: dict[str, Lens]
    seed: str = field(default_factory=lambda: uuid4().hex)
    revision: int = 0
    index: int = 0
    finished: bool = False
    mode: str = 'rules'
    mode_notice: str = RULES_NOTICE
    model_calls: int = 0
    decisions: list[dict[str, Any]] = field(default_factory=list)
    review_requested: bool = False
    custodian: str = ''
    read_rights: str = ''
    outcome: str = ''
    lines: list[dict[str, Any]] = field(default_factory=list)
    timeline: Timeline = field(default_factory=Timeline)


@dataclass
class Session:
    id: str
    host_run: str | None
    game: Game
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


def _fail(status: int, message: str, **details: Any) -> HTTPException:
    return HTTPException(status, {'message': message, **details})


def _body(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _fail(422, '请求主体须为 JSON 对象。')
    return value


def _role(value: Any) -> str:
    if value not in ROLES:
        raise _fail(422, '角色须为 resident 或 teacher。')
    return value


def _host_run(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or not 1 <= len(value) <= 160 or not value.isprintable() or any(c.isspace() for c in value):
        raise _fail(422, 'host_run 须为 1 至 160 个无空白字符。')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise _fail(422, 'host_run 须为有效的 Unicode 文本。') from exc
    return value


def _text(value: Any, limit: int = 360) -> str:
    if not isinstance(value, str):
        return ''
    return value.encode('utf-8', 'replace').decode('utf-8').strip()[:limit]


def _id(value: Any) -> str:
    return _text(value, 160)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _host_json(base: str, path: str) -> Any:
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    request = Request(base + path, headers={'Accept': 'application/json'}, method='GET')
    with opener.open(request, timeout=HOST_TIMEOUT) as response:
        data = response.read(HOST_LIMIT + 1)
    if len(data) > HOST_LIMIT:
        raise ValueError('Host response exceeds size limit')
    return json.loads(data)


def _objects(value: Any, keys: tuple[str, ...], depth: int = 3):
    if isinstance(value, dict):
        yield value
        if depth:
            for key in keys:
                yield from _objects(value.get(key), keys, depth - 1)


def _run_ids(value: dict[str, Any]) -> set[str]:
    ids = {_id(value.get(key)) for key in ('run_id', 'runId', 'current_run_id', 'currentRunId')}
    for key in ('run', 'current_run', 'currentRun'):
        run = value.get(key)
        if isinstance(run, dict):
            ids.add(_id(run.get('id')) or _id(run.get('run_id')))
        else:
            ids.add(_id(run))
    return ids - {''}


def _world_runs(world: Any) -> tuple[set[str], list[dict[str, Any]]]:
    containers = list(_objects(world, ('data', 'state', 'world', 'run', 'progress', 'current_run', 'currentRun')))
    ids: set[str] = set()
    for obj in containers:
        ids.update(_run_ids(obj))
    return ids, containers


def _unwrap_lens(raw: Any, run_id: str) -> dict[str, Any]:
    containers = list(_objects(raw, ('data', 'lens')))
    for obj in containers:
        if isinstance(obj.get('char'), dict):
            declared: set[str] = set()
            for container in containers:
                declared.update(_run_ids(container))
            if declared != {run_id}:
                raise _fail(409, '原局角色视图与交接编号不一致。')
            return obj
    raise _fail(502, '原局角色视图格式无效。')


def _log_rows(raw: Any, run_id: str) -> list[Any]:
    if isinstance(raw, list):
        return raw
    for obj in _objects(raw, ('data', 'log', 'result')):
        if _run_ids(obj) - {run_id}:
            raise _fail(409, '原局日志与交接编号不一致。')
        for key in ('events', 'logs', 'log', 'records', 'entries', 'items', 'data', 'choices'):
            if isinstance(obj.get(key), list):
                return obj[key]
    raise _fail(502, '原局日志格式无效。')


def _character_id(role: str, lens: dict[str, Any]) -> str:
    char = lens['char']
    return _id(char.get('char_id')) or _id(char.get('id')) or _id(lens.get('char_id')) or role


def _finite(value: Any) -> bool:
    return type(value) in (int, float) and -100 <= value <= 100 and math.isfinite(value)


def _new_lens(role: str, snapshot: dict[str, Any] | None, choices: list[dict[str, str]]) -> Lens:
    samples = SAMPLE_TRAITS[role]
    if snapshot is None:
        return Lens(ROLE_NAMES[role], role, samples.copy())

    char = snapshot['char']
    raw_traits = char.get('branch_start_traits') or char.get('traits')
    raw_traits = raw_traits if isinstance(raw_traits, dict) else {}
    scale = 100.0 if any(_finite(raw_traits.get(key)) and abs(raw_traits[key]) > 1 for key in TRAITS) else 1.0
    traits = {key: float(raw_traits[key]) if _finite(raw_traits.get(key)) else samples[key] * scale for key in TRAITS}
    lens = Lens(_text(char.get('name'), 80) or ROLE_NAMES[role], _character_id(role, snapshot), traits, scale)
    own_choices = snapshot.get('own_choices')
    labels: dict[tuple[str, str], str] = {}
    if isinstance(own_choices, list):
        for item in own_choices:
            if isinstance(item, dict) and _id(item.get('char_id')) in ('', role, lens.char_id):
                key = (_id(item.get('node_id')), _id(item.get('option_id')))
                label = _text(item.get('label') or item.get('option_label') or item.get('description'), 160)
                if all(key) and label:
                    labels[key] = label

    raw_beliefs = snapshot.get('beliefs')
    if isinstance(raw_beliefs, list):
        for index, item in enumerate(raw_beliefs[-24:]):
            row = item if isinstance(item, dict) else {}
            belief = _text(row.get('claim_text') or row.get('text') or item)
            if belief:
                key = f'host_belief_{index}'
                lens.beliefs[key] = belief
                lens.belief_metadata[key] = {
                    name: row[name] for name in ('kind', 'source_char', 'source_msg', 'depth', 'confidence', 'status', 'claim')
                    if name in row
                }

    for index, event in enumerate(choices[-64:]):
        node, option = event['node_id'], event['option_id']
        label = labels.get((node, option))
        lens.own_choices.append(dict(event, label=label) if label else event.copy())
        recorded = f'原局已记录我的选择（节点 {node}，选项 {option}）'
        lens.beliefs[f'host_choice_{index}'] = f'{recorded}：{label}。' if label else f'{recorded}。'
    return lens


async def _host_lenses(base: str, run_id: str) -> dict[str, Lens]:
    if not base:
        raise _fail(503, '当前服务未配置原局连接。')
    try:
        url = urlsplit(base)
        if url.scheme not in ('http', 'https') or not url.hostname or url.username is not None or url.password is not None or url.query or url.fragment:
            raise ValueError('Invalid host URL')
        _ = url.port
        paths = ['/api/world/state', '/api/log?' + urlencode({'run_id': run_id})]
        paths.extend(f'/api/lens/character/{role}' for role in ROLES)
        world, log, *snapshots = await asyncio.gather(*(asyncio.to_thread(_host_json, base, path) for path in paths))
    except (OSError, ValueError, TimeoutError) as exc:
        raise _fail(502, '暂时无法读取原局状态、选择日志或角色视图。') from exc

    world_ids, containers = _world_runs(world)
    if world_ids != {run_id}:
        raise _fail(409, '交接编号与原局当前局次不一致。')
    if world.get('phase') not in ('branch', 'finished'):
        raise _fail(409, '原局尚未完成五轮主线选择。')
    completed = [obj.get(key) for obj in containers for key in ('completed_rounds', 'rounds_completed', 'completedRounds')]
    completed = [value for value in completed if type(value) is int]
    if completed and max(completed) < 5:
        raise _fail(409, '请在原局完成五轮后再进入支线。')

    lenses = {role: _unwrap_lens(raw, run_id) for role, raw in zip(ROLES, snapshots)}
    char_roles = {_character_id(role, lenses[role]): role for role in ROLES}
    char_roles.update({role: role for role in ROLES})
    choices: dict[str, list[dict[str, str]]] = {role: [] for role in ROLES}
    seen: set[tuple[str, str, str]] = set()
    has_choice = False
    for event in _log_rows(log, run_id):
        if not isinstance(event, dict) or event.get('type') != 'player_choice':
            continue
        payload = event.get('payload')
        if not isinstance(payload, dict) or (_run_ids(event) | _run_ids(payload)) - {run_id}:
            continue
        char_id, node, option = (_id(payload.get(key)) for key in ('char_id', 'node_id', 'option_id'))
        if not (char_id and node and option):
            continue
        has_choice = True
        role = char_roles.get(char_id)
        if role is None or (role, node, option) in seen:
            continue
        seen.add((role, node, option))
        choices[role].append({'char_id': char_id, 'node_id': node, 'option_id': option})
    if not has_choice or any(len({row['node_id'] for row in choices[role]}) != 5 for role in ROLES):
        raise _fail(409, '原局日志尚未记录两名玩家各五轮的选择。')
    return {role: _new_lens(role, lenses[role], choices[role]) for role in ROLES}


def _load_gateway(root: str) -> Any:
    server = Path(root).expanduser().resolve() / 'server'
    package_name = '_echotown_branch_ab_' + uuid4().hex
    package = types.ModuleType(package_name)
    package.__package__ = package_name
    package.__path__ = [str(server)]
    package.__spec__ = importlib.machinery.ModuleSpec(package_name, loader=None, is_package=True)
    package.__spec__.submodule_search_locations = package.__path__
    module_name = f'{package_name}.model'
    spec = importlib.util.spec_from_file_location(module_name, server / 'model.py')
    if spec is None or spec.loader is None:
        raise ImportError('AB model module is unavailable')
    module = importlib.util.module_from_spec(spec)
    sys.modules[package_name] = package
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        gateway = module.LLMGateway()
        if not callable(getattr(gateway, 'decide', None)):
            raise TypeError('AB gateway has no decision method')
        return gateway
    except Exception:
        for name in tuple(sys.modules):
            if name == package_name or name.startswith(package_name + '.'):
                sys.modules.pop(name, None)
        raise


def _decision_value(value: Any, key: str) -> Any:
    return value.get(key) if isinstance(value, Mapping) else getattr(value, key, None)


def _selected_option(result: Any, allowed: set[str], depth: int = 0) -> str | None:
    if depth > 2 or result is None:
        return None
    if isinstance(result, str):
        value = result.strip()
        if value in allowed:
            return value
        if value.startswith('{') and len(value) <= 8192:
            try:
                return _selected_option(json.loads(value), allowed, depth + 1)
            except (ValueError, RecursionError):
                return None
        return None
    if any(_decision_value(result, key) is True for key in ('fallback', 'used_fallback')):
        return None
    for key in ('mode', 'source', 'decision_mode'):
        value = _decision_value(result, key)
        if isinstance(value, str) and value.lower() in ('rule', 'rules', 'fallback', 'deterministic', 'rules_fallback'):
            return None
    for key in ('option_id', 'selected_option_id', 'chosen_option_id', 'action_id', 'selected_action_id', 'chosen_action_id', 'action', 'decision', 'selected_action', 'choice'):
        option = _selected_option(_decision_value(result, key), allowed, depth + 1)
        if option is not None:
            return option
    return None


def _proposal_issue(result: Any, option: str | None, lens: Lens, evidence_key: str) -> str | None:
    if option is None:
        return 'candidate_invalid'
    keys = _decision_value(result, 'trait_keys')
    if not keys:
        return 'traits_not_cited'
    if not isinstance(keys, list) or not all(isinstance(key, str) and key in lens.traits for key in keys):
        return 'traits_invalid'
    basis = _decision_value(result, 'basis')
    if (not isinstance(basis, list)
            or not all(isinstance(key, str) and key in lens.beliefs for key in basis)
            or evidence_key not in basis):
        return 'evidence_invalid'
    explanation = _decision_value(result, 'explanation')
    if not isinstance(explanation, str) or not 0 < len(explanation.strip()) <= 200:
        return 'explanation_invalid'
    return None


class ABEngine:
    def __init__(self, root: str):
        self.root = root
        self.gateway: Any = None
        self.load_task: asyncio.Task[Any] | None = None

    @property
    def state(self) -> str:
        if not self.root:
            return 'disabled'
        if self.gateway is not None:
            return 'ready'
        if self.load_task is not None and self.load_task.done():
            return 'unavailable'
        return 'configured'

    async def decide(self, lens: Lens, stage: dict, choices: dict[str, Choice], fallback: str,
                     evidence_key: str) -> tuple[str, str, str, Any, dict]:
        started = monotonic()
        if not self.root:
            return fallback, 'rules', RULES_NOTICE, {}, {'reason': 'not_configured'}
        http_status = None
        try:
            async with asyncio.timeout(AB_TIMEOUT) as deadline:
                if self.gateway is None:
                    if self.load_task is None:
                        self.load_task = asyncio.create_task(asyncio.to_thread(_load_gateway, self.root))
                    self.gateway = await asyncio.shield(self.load_task)
                context = {
                    'character': {'char_id': lens.char_id, 'role': lens.name, 'traits': _normalized_traits(lens),
                                  'persona_zh': '结合当前性格与自己收到的转述选择行动。可以采信、存疑或核实。若转述影响了行动，请在 basis 引用对应 belief_id。用 trait_keys 标出实际使用的维度。'},
                    'trait_schema': [{'key': key, 'low': low, 'high': high}
                                     for key, (low, high) in TRAIT_POLES.items()],
                    'beliefs': [{'belief_id': key, 'claim_text': text, **lens.belief_metadata.get(key, {})}
                                for key, text in lens.beliefs.items()],
                    'allowed_actions': [{'option_id': key, 'type': 'archive_action', 'description': choice.label,
                                         'required_belief_ids': [evidence_key],
                                         'trait_weights': ACTION_WEIGHTS[key]} for key, choice in choices.items()],
                    'recent_experiences': [{'kind': 'observe', 'summary': stage['notice']}],
                }
                result = await self.gateway.decide(context)
                if deadline.expired() or monotonic() - started >= AB_TIMEOUT:
                    raise TimeoutError
                option = _selected_option(result, set(choices))
                http_status = 200
            reason = _proposal_issue(result, option, lens, evidence_key)
            if option is not None and reason is None:
                return option, 'live', LIVE_NOTICE, result, {
                    'reason': None, 'http_status': http_status, 'elapsed_ms': round((monotonic() - started) * 1000),
                }
        except TimeoutError:
            reason = 'timeout'
        except Exception as error:
            reason = getattr(error, 'reason', 'model_error')
            http_status = getattr(error, 'http_status', None)
        return fallback, 'fallback', FALLBACK_NOTICE, {}, {
            'reason': reason, 'http_status': http_status, 'elapsed_ms': round((monotonic() - started) * 1000),
        }


async def decide_action(ab, draft, lens, stage, choices, fallback, evidence_key):
    """One committed action per stage. Only transient transport failures get another request."""
    started = monotonic()
    attempts = []
    for index in range(MAX_ATTEMPTS_PER_ACTION):
        if ab.root and draft.model_calls >= MODEL_CALLS_PER_GAME:
            result = fallback, 'fallback', FALLBACK_NOTICE, {}, {'reason': 'call_budget', 'http_status': None}
            break
        if ab.root:
            draft.model_calls += 1
        result = await ab.decide(lens, stage, choices, fallback, evidence_key)
        audit = result[-1]
        if ab.root:
            attempts.append(dict(audit))
        if audit.get('reason') not in RETRYABLE_FAILURES or index + 1 == MAX_ATTEMPTS_PER_ACTION:
            break
        await asyncio.sleep(0.5 * 2 ** index)
    action, source, notice, proposal, audit = result
    return action, source, notice, proposal, {
        **audit, 'elapsed_ms': round((monotonic() - started) * 1000), 'attempts': attempts,
    }


def _line(
    game: Game,
    speaker: str,
    text: str,
    evidence: dict[str, Any] | None = None,
    *,
    transmission: dict[str, Any] | None = None,
) -> str:
    stage_id = STAGES[game.index]['id']
    line_id = f'{stage_id}-{len(game.lines) + 1}'
    kind = 'narration' if speaker in {'档案馆','叙述者','复核登记','封存登记','家属联络登记','封存回执','后续登记'} else 'dialogue'
    game.timeline.append(stage_id, kind, speaker, text, evidence, line_id=line_id)
    game.lines.append({'id': line_id, 'stage_id': stage_id, 'speaker': speaker, 'text': text, 'evidence': evidence,
                       'transmission': transmission})
    return line_id


def _all_believe(game: Game, key: str, text: str, line_id: str | None = None) -> None:
    for lens in game.lenses.values():
        lens.beliefs[key] = text
        lens.belief_metadata[key] = {'kind': 'observed', 'confidence': 1., 'line_id': line_id}


def _enter_stage(game: Game, *, previous_variant: str | None = None) -> str:
    stage = STAGES[game.index]
    notice_id = game.timeline.append(stage['id'], 'narration', '叙述者', stage['notice'])
    if game.index == 0:
        _all_believe(game, 'review_notice', '记录待复核。', notice_id)
    elif game.index == 1:
        _all_believe(game, 'seal_deadline', '档案须在九点前封存，保管人和查阅权限由交接登记载明。', notice_id)
    else:
        request_id = _line(game, '家属', '他平时哪怕晚回一会儿，也会先说一声。你们有办法查到他是否平安吗？')
        _all_believe(game, 'family_uncertainty', '家属请求核对管理员是否平安。管理员的去向、时间和地点均待核实。', request_id)

    previous_line_id = None
    entries = stage_lines(stage['id'], game.seed, previous_variant=previous_variant,
                          participants={role: {'name': lens.name, 'trait_values': _normalized_traits(lens),
                                               'raw_traits': lens.traits.copy(), 'scale': lens.scale}
                                        for role, lens in game.lenses.items()})
    for entry in entries:
        hop = entry['transmission']
        if hop is not None:
            hop['source_line_id'] = previous_line_id
        line_id = _line(game, entry['speaker'], entry['text'], entry['evidence'], transmission=hop)
        previous_line_id = line_id
        if hop is not None and hop['receiver_role'] in game.lenses:
            listener = game.lenses[hop['receiver_role']]
            listener.beliefs[line_id] = f'未经核实的转述：{entry["text"]}'
            listener.belief_metadata[line_id] = {
                'kind': 'rumor', 'source_char': entry['speaker'], 'source_msg': line_id,
                'depth': hop['depth'], 'claim': hop['after_claim'],
            }
    if game.index == 2 and game.read_rights:
        _line(game, '封存回执', game.custodian + '。' + game.read_rights)
    return entries[2]['transmission']['selection']['variant_id']


def _adjust(lens: Lens, deltas: dict[str, float]) -> None:
    for key, delta in deltas.items():
        updated = lens.traits[key] + delta * lens.scale
        floor = -lens.scale if lens.traits[key] < 0 else 0.0
        lens.traits[key] = round(min(lens.scale, max(floor, updated)), 4)


def _normalized_traits(lens: Lens) -> dict[str, float]:
    return {key: max(0., min(1., value / lens.scale)) for key, value in lens.traits.items()}


def _rule_candidates(traits: dict[str, float], choices: dict[str, Choice]) -> list[dict[str, Any]]:
    candidates = []
    for action, choice in choices.items():
        configured = ACTION_WEIGHTS[action]
        weights = {key: configured.get(key, 0.) for key in TRAITS}
        contributions = {key: (traits[key] - .5) * weight for key, weight in weights.items()}
        candidates.append({
            'action_id': action, 'label': choice.label,
            'score': round(sum(contributions[key] for key in configured), 6),
            'trait_weights': weights, 'trait_contributions': contributions,
        })
    return candidates


def _rule_explanation(selected: dict[str, Any], candidates: list[dict[str, Any]]) -> str:
    score = selected['score']
    label = selected['label']
    if sum(candidate['score'] == score for candidate in candidates) > 1:
        return f'「{label}」的性格总分为 {score:.6g}，与其他最高分选项持平，按候选顺序选取。'
    key, contribution = max(selected['trait_contributions'].items(), key=lambda item: item[1])
    if contribution > 0:
        return f'「{label}」的性格总分最高（{score:.6g}），{key} 维的正向贡献最大（{contribution:+.6g}）。'
    return f'「{label}」的性格总分最高（{score:.6g}）。'


def _decision_evidence(lens: Lens, keys: list[str], usage: str) -> list[dict[str, Any]]:
    evidence = []
    for key in keys:
        metadata = lens.belief_metadata.get(key, {})
        line_id = metadata.get('line_id')
        if metadata.get('source_msg') == key:
            line_id = key
        evidence.append({
            'belief_id': key, 'text': lens.beliefs[key], 'kind': metadata.get('kind'),
            'usage': usage, 'line_id': line_id,
        })
    return evidence


def _apply_choice(game: Game, role: str, action_id: str, choice: Choice) -> str:
    stage_id = STAGES[game.index]['id']
    lens = game.lenses[role]
    _adjust(lens, choice.deltas)
    speaker = ('复核登记', '封存登记', '家属联络登记')[game.index]
    line_id = _line(game, speaker, choice.record)
    belief_id = f'{stage_id}_choice'
    lens.beliefs[belief_id] = choice.belief
    lens.belief_metadata[belief_id] = {'kind': 'own_action', 'line_id': line_id}
    if game.index == 0:
        game.review_requested = action_id == 'review_request'
        if game.review_requested:
            _all_believe(game, 'review_application', '复核申请已登记，随档案移交。', line_id)
        return 'review_check_receipt' if game.review_requested else 'review_check_text'
    if game.index == 1:
        return 'seal_check_permission' if action_id == 'seal_standard' else 'seal_check_signatures'
    return 'family_check_privacy' if action_id == 'family_contact' else 'family_check_registration'


def _advance(game: Game, action_id: str) -> None:
    if game.index == 1:
        game.custodian, game.read_rights = SEAL_TERMS[action_id]
        if game.review_requested:
            game.read_rights += '已登记的申请人可以凭回执核对移交登记。'
        text = f'档案已于九点前按规定封存。{game.custodian}。{game.read_rights}'
        line_id = _line(game, '封存登记', text)
        _all_believe(game, 'seal_result', f'{game.custodian}。{game.read_rights}', line_id)
    if game.index == 2:
        family_result = FAMILY_OUTCOMES[action_id]
        game.outcome = f'档案已于九点前封存，{game.custodian}。{game.read_rights}{family_result}管理员去向仍待核实。'
        line_id = _line(game, '后续登记', game.outcome)
        _all_believe(game, 'family_result', family_result, line_id)
        game.finished = True
        return
    game.index += 1
    _enter_stage(game)


def _view(session: Session, role: str) -> dict[str, Any]:
    game = session.game
    lens = game.lenses[role]
    decisions = [decision for decision in game.decisions if decision['role'] == role]
    return {
        'id': session.id,
        'revision': game.revision,
        'stage': STAGES[game.index].copy(),
        'finished': game.finished,
        'actor': None if game.finished else game.lenses[ACTORS[game.index]].name,
        'mode': game.mode,
        'mode_notice': game.mode_notice,
        'role': role,
        'lines': deepcopy(game.lines),
        'feed': game.timeline.view(role),
        'lens': {'name': lens.name, 'traits': lens.traits.copy(), 'beliefs': list(lens.beliefs.values()),
                 'belief_records': _decision_evidence(lens, list(lens.beliefs), 'known')},
        'outcome': game.outcome,
        'host_run': session.host_run,
        'experience': 'host' if session.host_run is not None else 'independent',
        'own_choices': deepcopy(lens.own_choices),
        'last_decision': decisions[-1] if decisions else None,
        'decisions': decisions,
        'seal': {'sealed': bool(game.custodian), 'custodian': game.custodian, 'read_rights': game.read_rights},
    }


def create_app() -> FastAPI:
    tasks: set[asyncio.Task] = set()

    @asynccontextmanager
    async def lifespan(_app):
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    application = FastAPI(title='EchoTown 附加支线', lifespan=lifespan)
    sessions: dict[str, Session] = {}
    host_sessions: dict[str, Session] = {}
    last_review_variants: dict[tuple, str] = {}
    registry_lock = asyncio.Lock()
    host_base = os.getenv('ECHO_HOST_URL', '').strip().rstrip('/')
    configured = all(os.environ.get(k, '').strip() for k in ('ECHO_LLM_KEY', 'ECHO_LLM_MODEL', 'ECHO_LLM_BASE_URL'))
    ab = ABEngine(os.getenv('ECHO_AB_ROOT', '').strip() if configured else '')

    async def play(session: Session) -> None:
        while not session.game.finished:
            await asyncio.sleep(SCENE_DELAY)
            current = session.game
            draft = deepcopy(current)
            stage = STAGES[draft.index]
            role = ACTORS[draft.index]
            lens = draft.lenses[role]
            choices = CHOICES[draft.index]
            trait_snapshot = lens.traits.copy()
            traits = _normalized_traits(lens)
            candidates = _rule_candidates(traits, choices)
            selected = max(candidates, key=lambda candidate: candidate['score'])
            evidence_key = STAGE_EVIDENCE[draft.index]
            action, source, draft.mode_notice, proposal, model = await decide_action(
                ab, draft, lens, stage, choices, selected['action_id'], evidence_key,
            )
            draft.mode = 'live' if source == 'live' else 'rules'
            choice = choices[action]
            if source == 'live':
                explanation = _decision_value(proposal, 'explanation')
                basis_ids = _decision_value(proposal, 'basis')
                trait_keys = _decision_value(proposal, 'trait_keys')
                evidence = _decision_evidence(lens, basis_ids, 'cited')
                scores = None
                candidates = [dict(candidate, score=None, trait_weights=None, trait_contributions=None)
                              for candidate in candidates]
            else:
                explanation = _rule_explanation(selected, candidates)
                basis_ids = []
                trait_keys = [key for key, contribution in selected['trait_contributions'].items() if contribution]
                evidence = _decision_evidence(lens, [evidence_key], 'context')
                scores = {candidate['action_id']: candidate['score'] for candidate in candidates}
            thought_id = draft.timeline.append(stage['id'], 'thought', lens.name, explanation, role=role)
            line_id = _line(draft, lens.name, '我的决定是：' + choice.label + '。')
            reply = _apply_choice(draft, role, action, choice)
            speaker, text, _ = RESPONSES[draft.index][reply]
            draft.decisions.append({
                'role': role, 'stage': stage['title'], 'stage_id': stage['id'],
                'line_id': line_id, 'thought_id': thought_id, 'choice': choice.label, 'action_id': action,
                'source': source, 'mode': draft.mode, 'explanation': explanation, 'response': text,
                'judgments': _decision_value(proposal, 'judgments') or [],
                'basis': [lens.beliefs[key] for key in basis_ids],
                'audit': {'trait_values': traits, 'trait_snapshot': trait_snapshot, 'trait_scale': lens.scale,
                          'trait_keys': trait_keys, 'rule_scores': scores, 'candidates': candidates,
                          'evidence': evidence, 'model': model, 'basis_ids': basis_ids,
                          'candidate_ids': list(choices)},
            })
            _line(draft, speaker, text)
            _advance(draft, action)
            draft.revision += 1
            async with session.lock:
                if session.game is not current:
                    continue
                session.game = draft

    def find_session(session_id: str) -> Session:
        session = sessions.get(session_id)
        if session is None:
            raise _fail(404, '找不到该支线会话。')
        return session

    @application.get('/api/branch/health')
    async def health() -> dict[str, Any]:
        return {'status': 'ok', 'host_configured': bool(host_base), 'ab': ab.state}

    @application.post('/api/branch/sessions')
    async def create_session(body: Any = Body(None)) -> dict[str, Any]:
        data = {} if body is None else _body(body)
        role = _role(data.get('role', 'resident'))
        host_run = _host_run(data.get('host_run'))
        session = host_sessions.get(host_run) if host_run is not None else None
        if session is not None:
            async with session.lock:
                return _view(session, role)

        lenses = await _host_lenses(host_base, host_run) if host_run is not None else {
            key: _new_lens(key, None, []) for key in ROLES
        }
        async with registry_lock:
            session = host_sessions.get(host_run) if host_run is not None else None
            if session is None:
                # Index by both players' mainline choices, irrespective of arrival order.
                # The empty history is also a valid key for direct branch replays.
                history = tuple((role_id, tuple(sorted((row['node_id'], row['option_id'])
                                                       for row in lenses[role_id].own_choices)))
                                for role_id in ROLES)
                game = Game(lenses)
                last_review_variants[history] = _enter_stage(game, previous_variant=last_review_variants.get(history))
                session = Session(uuid4().hex, host_run, game)
                sessions[session.id] = session
                task = asyncio.create_task(play(session))
                tasks.add(task)
                task.add_done_callback(tasks.discard)
                if host_run is not None:
                    host_sessions[host_run] = session
        async with session.lock:
            return _view(session, role)

    @application.get('/api/branch/sessions/{id}')
    async def get_session(id: str, role: str = 'resident') -> dict[str, Any]:
        role = _role(role)
        session = find_session(id)
        async with session.lock:
            return _view(session, role)

    return application


app = create_app()
