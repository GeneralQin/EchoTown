"""Story sources and recorded retellings for the staged branches."""

import random

from cognition.engine.quantified import distort_quantified


def _claim(actor, act, object_, *, time=None, certainty='seen'):
    return dict(actor=actor, act=act, object=object_, place=None, time=time,
                intent=None, certainty=certainty, intensity=0, tone='neutral')


_STAGES = {
    'review': {
        'speakers': ('档案馆', '公告员', '街坊', '过路人'),
        'source': _claim('管理员', '待复核', '辞职文件'),
        'rumors': {
            'removed': _claim('管理员', '被撤职', None, time='已经', certainty='heard'),
            'suspended': _claim('管理员', '被停职', None, time='已经', certainty='heard'),
            'resigned': _claim('管理员', '办完离职手续', None, time='已经', certainty='heard'),
        },
        'motives': ('平息争议', '给外界一个交代'),
    },
    'seal': {
        'speakers': ('档案馆', '值班员', '来访者', '楼下的邻居'),
        'source': _claim('档案馆', '封存', '原件', time='今晚九点前'),
        'rumors': {
            'destroy': _claim('档案馆', '销毁', '原件', time='今晚九点前', certainty='guess'),
            'replace': _claim('档案馆', '调换', '原件', time='今晚九点前', certainty='guess'),
            'hide': _claim('档案馆', '藏起', '原件', time='今晚九点前', certainty='guess'),
        },
        'motives': ('让人查不到原件', '避开后续追问'),
    },
    'family': {
        'speakers': ('叙述者', '值班者', '邻居', '钟楼旁的路人'),
        'source': _claim('他', '想离开', '钟楼', certainty='guess'),
        'rumors': {
            'family': _claim('他', '想离开', '家人', certainty='heard'),
            'town': _claim('他', '想离开', '小镇', certainty='heard'),
            'fled': _claim('他', '偷偷离开了', '小镇', time='早就', certainty='heard'),
        },
        'motives': ('一个人生活', '避开家里的争执'),
    },
}

_FIELDS = {
    'actor': '人物', 'act': '行动', 'object': '对象', 'place': '地点',
    'time': '时间', 'intent': '动机', 'intent_expression': '动机表述',
    'certainty': '确定程度', 'intensity': '夸张程度', 'tone': '语气',
}
_VALUES = {
    'certainty': {'seen': '亲见', 'heard': '听闻', 'guess': '推测'},
    'intent_expression': {'tentative': '推测', 'asserted': '断言'},
    'intensity': {0: '平实', 1: '夸张', 2: '强烈夸张'},
    'tone': {'neutral': '中性', 'negative': '负面', 'strong_negative': '强烈负面'},
}
RELAY_TYPE_WEIGHTS = {'omit': 5, 'drop_hedge': 4, 'infer': 3, 'exaggerate': 2, 'taint': 1}
# Gameplay calibration: risk taking increases, deliberation reduces the chance of changing a report.
RELAY_TRAIT_WEIGHTS = {'R': .8, 'D': -.8}
RELAY_ROLES = {'review': ('resident', 'teacher'), 'seal': ('teacher', 'resident'),
               'family': ('resident', 'teacher')}
_TYPE_NAMES = {
    'omit': '省略', 'drop_hedge': '弱化不确定性', 'infer': '推断',
    'exaggerate': '夸大', 'taint': '评价色彩',
}


def _render(stage, claim):
    actor = claim['actor']
    act = claim['act']
    obj = claim.get('object') or ''
    time = claim.get('time') or ''
    certainty = claim.get('certainty')

    if stage == 'review' and act == '待复核':
        text = f'档案馆公布了一批需要复核的记录，其中包括{actor}的{obj}。记录待复核。'
    elif stage == 'review':
        hedge = {'guess': '可能', 'heard': '听说', 'seen': ''}[certainty]
        text = f'{hedge}{actor}{time}{act}{obj}了。'
    elif stage == 'seal':
        timing = f'在{time}' if time else ''
        if act == '封存':
            text = f'{actor}将{timing}按规定{act}{obj}。'
        elif certainty == 'guess':
            text = f'{actor}可能会{timing}{act}{obj}。'
        else:
            attribution = '听说' if certainty == 'heard' else ''
            text = f'{attribution}{actor}将{timing}{act}{obj}。'
    else:
        hedge = {'guess': '也许', 'heard': '听说', 'seen': ''}[certainty]
        text = f'{hedge}{actor}{time}{act}{obj}，早有迹象。'

    intent = claim.get('intent')
    if intent:
        if claim.get('intent_expression') == 'asserted':
            text += f'说是为了{intent}。'
        else:
            text += f'也许是为了{intent}。'

    text += {1: '这事可不小。', 2: '这事可太严重了。'}.get(claim.get('intensity'), '')
    text += {
        'negative': '听着就让人不安。',
        'strong_negative': '这事真叫人气愤。',
    }.get(claim.get('tone'), '')
    return text


def _changes(before, after):
    return [
        {'field': field, 'before': before.get(field), 'after': after.get(field)}
        for field in _FIELDS
        if before.get(field) != after.get(field)
    ]


def _describe(diff):
    field = diff['field']
    label = _FIELDS[field]
    names = _VALUES.get(field, {})
    before = diff['before']
    after = diff['after']
    if before is None:
        return f'加入{label}“{names.get(after, after)}”'
    if after is None:
        return f'省略{label}“{names.get(before, before)}”'
    return f'{label}从“{names.get(before, before)}”改成“{names.get(after, after)}”'


def _record(lines, stage, chain, before, after, source_text, algorithm, *, incoming_confidence,
            receiver, receiver_role, sender_role, outcome, operations=None, engine_diff=None,
            inputs=None, selection=None):
    original = _render(stage, before)
    retelling = _render(stage, after)
    diffs = _changes(before, after)
    evidence = None
    if diffs and original != retelling:
        evidence = {
            'original': original,
            'retelling': retelling,
            'change': '，'.join(_describe(diff) for diff in diffs),
            'source': chain[-2],
            'chain': list(chain),
            'origin': chain[0],
            'source_text': source_text,
            'algorithm': algorithm,
            'diffs': diffs,
            'index': len(lines),
        }
    trace = {
        'algorithm': algorithm, 'source': chain[-2], 'speaker': chain[-1],
        'sender': chain[-1], 'receiver': receiver, 'sender_role': sender_role,
        'receiver_role': receiver_role, 'outcome': outcome,
        'before_claim': dict(before), 'after_claim': dict(after),
        'original': original, 'retelling': retelling, 'diffs': diffs,
        'incoming_confidence': incoming_confidence,
        'depth': len(chain) - 2,
        'operations': operations or [], 'engine_diff': engine_diff or [], 'inputs': inputs,
    }
    if selection is not None:
        trace['selection'] = selection
    if evidence is not None and inputs is not None:
        evidence['inputs'] = inputs
        evidence['operations'] = [op for op in operations if op['applied']]
        evidence['change'] = f'{_TYPE_NAMES[inputs["type_draw"]["selected"]]}。{evidence["change"]}'
    lines.append({'speaker': chain[-1], 'text': retelling, 'evidence': evidence, 'transmission': trace})


def stage_lines(stage_id, run_seed, *, previous_variant=None, participants=None):
    """Return the source, its accurate quote, and two successive retellings.

    Evidence indices are zero-based positions in the returned list.
    """
    stage = _STAGES.get(stage_id)
    if stage is None:
        return []

    # Separate streams keep a later hop stable if the first hop changes how it samples.
    rumor_rng = random.Random(f'archive-transmission:v2:{run_seed}:{stage_id}:rumor')
    relay_rng = random.Random(f'archive-transmission:v2:{run_seed}:{stage_id}:relay')
    speakers = stage['speakers']
    sender_role = receiver_role = None
    listener_name = '在场听众'
    personality_args = {}
    if participants is not None:
        sender_role, receiver_role = RELAY_ROLES[stage_id]
        sender = participants[sender_role]
        speakers = (*speakers[:3], sender['name'])
        listener_name = participants[receiver_role]['name']
        personality_args = {'speaker_traits': sender['trait_values'], 'trait_weights': RELAY_TRAIT_WEIGHTS}
    source = stage['source']
    candidates = [variant for variant in stage['rumors'] if variant != previous_variant]
    variant_index = rumor_rng.randrange(len(candidates))
    variant = candidates[variant_index]
    rumor = stage['rumors'][variant]
    source_text = _render(stage_id, source)
    lines = [{'speaker': speakers[0], 'text': source_text, 'evidence': None, 'transmission': None}]
    _record(lines, stage_id, speakers[:2], source, source, source_text, '固定原文引用',
            incoming_confidence=.45 if source['certainty'] == 'guess' else 1.,
            receiver=speakers[2], receiver_role=None, sender_role=None, outcome='quote',
            selection={'selected': 'quote', 'draw_kind': 'fixed', 'candidates': ['quote'],
                       'probabilities': {'quote': 1.}, 'roll': None})
    _record(lines, stage_id, speakers[:3], source, rumor, source_text,
            '剧情传闻抽样', incoming_confidence=.45 if source['certainty'] == 'guess' else 1.,
            receiver=speakers[3], receiver_role=sender_role, sender_role=None, outcome='story_variant',
            selection={'variant_id': variant, 'selected': variant, 'probability': 1 / len(candidates),
                       'draw_kind': 'uniform_index', 'roll': variant_index, 'candidates': candidates,
                       'probabilities': {key: 1 / len(candidates) for key in candidates}})

    confidence = 0.45 if rumor['certainty'] == 'guess' else 0.7
    sampled, operations, engine_diff, inputs = distort_quantified(
        {'claim': dict(rumor), 'confidence': confidence},
        {'default_identity': 0.6},
        {'details': ['time', 'intent'], 'infer_values': {'intent': list(stage['motives'])}},
        sender_role or speakers[3], receiver_role or listener_name,
        relay_rng, type_weights=RELAY_TYPE_WEIGHTS, **personality_args,
    )
    if participants is not None:
        # Keep the handoff's display units alongside the normalized values used by the draw.
        inputs['personality']['raw_traits'] = dict(sender.get('raw_traits', sender['trait_values']))
        inputs['personality']['scale'] = sender.get('scale', 1.)
    _record(lines, stage_id, speakers, rumor, sampled, source_text,
            'A 引擎抽样', incoming_confidence=confidence, operations=operations, engine_diff=engine_diff,
            receiver=listener_name, sender_role=sender_role, receiver_role=receiver_role,
            outcome=inputs['type_draw']['selected'], inputs=inputs, selection=inputs['type_draw'])
    return lines
