from copy import deepcopy
import json
from pathlib import Path
import unittest

from engine import Engine, rule_decide, EngineError
from engine.content import compose_scenario
from engine.models import validate_scenario
from tests.test_contract import proposal

ROOT = Path(__file__).resolve().parent.parent
MATRICES = [
    [[0,-3,3,0,-3,0],[0,6,3,-3,3,0],[0,0,3,3,0,0],[0,0,-3,6,3,0]],
    [[6,-3,3,0,0,0],[3,0,-3,6,3,0],[-6,3,0,3,3,0],[3,0,3,0,0,-3]],
    [[0,0,0,6,3,0],[0,3,0,3,3,0],[0,-3,-3,3,6,0],[3,3,3,0,3,0]],
    [[0,-3,3,0,-6,-3],[0,6,-3,3,6,6],[0,3,-3,6,6,-3],[0,-3,0,3,0,-6]],
    [[3,6,3,0,6,3],[3,-3,-3,6,3,-3],[3,0,6,0,0,-3],[-3,-6,0,-3,-3,-6]],
]


def load():
    return json.loads((ROOT / 'content/scenario.integration.json').read_text(encoding='utf-8'))


def play(e, selections=None):
    selections = selections or ['A'] * 5
    e.join_player('r', 'resident'); e.join_player('t', 'teacher')
    e.ready_player('r', e.run_id); e.ready_player('t', e.run_id)
    for index, letter in enumerate(selections):
        for pid in ('r', 't'):
            v = e.current_choice(pid)
            e.submit_choice({'run_id':e.run_id,'request_id':f'{pid}-{index}', 'player_id':pid,
                             'node_id':v['node_id'], 'option_id':letter, 'expected_revision':v['revision']})
    return e


class MainlineIntegration(unittest.TestCase):
    def test_01_initial_values_and_matrix_120_cells(self):
        s = validate_scenario(load())
        expected = {'mayor':[70,40,50,30,80,50],'guard':[90,40,50,30,20,50],
                    'resident':[40,50,50,50,50,50],'teacher':[50,60,50,50,50,50],
                    'doctor':[80,60,40,30,50,50]}
        for c in s['characters']:
            self.assertEqual([round(c['base_traits'][k]*100) for k in 'ARTDCE'], expected[c['char_id']])
        for node, rows in zip(s['main']['nodes'], MATRICES):
            for cid in s['player_character_ids']:
                for option, row in zip(node['options_by_player'][cid], rows):
                    self.assertEqual([round(option['trait_delta'][k]*100) for k in 'ARTDCE'], row)
        trait = next(t for t in s['trait_schema'] if t['key']=='D')
        self.assertEqual((trait['low'],trait['high']),('感性','理性'))

    def test_02_five_choices_update_only_players_and_preserve_memory(self):
        e = play(Engine(load(),7,'rules',log_dir=None))
        self.assertEqual(e.phase,'branch')
        expected = {'resident':[49,47,62,56,50,50], 'teacher':[59,57,62,56,50,50]}
        for cid, values in expected.items():
            lens = e.lens_character(cid)
            self.assertEqual([round(lens['char']['traits'][k]*100) for k in 'ARTDCE'], values)
            self.assertEqual(len(lens['own_choices']),5)
            self.assertEqual(len([x for x in lens['experiences'] if x['kind']=='main_observation']),6)
        for _ in range(5):
            ctx=e.prepare_step()
            cid=ctx['character']['char_id']
            self.assertEqual(next(t for t in ctx['trait_schema'] if t['key']=='D')['high'],'理性')
            if cid in expected:
                self.assertEqual(len([x for x in ctx['recent_experiences'] if x['kind']=='choice']),5)
                memories=[x for x in ctx['recent_experiences'] if x['kind']=='main_observation']
                self.assertEqual(len(memories),6)
                self.assertTrue(all(x['holder']==cid for x in memories))
                self.assertTrue(all(x['epistemic_status']=='presented_content_not_verified_truth' for x in memories))
                self.assertTrue(any('21:02' in x['text'] for x in memories))
            else:
                self.assertEqual(ctx['recent_experiences'],[])
                self.assertEqual(ctx['character']['traits'],e.lens_character(cid)['char']['base_traits'])
            expected_beliefs = 2 if cid in expected else 0
            self.assertEqual(len(ctx['beliefs']), expected_beliefs)
            e.commit_decision(ctx, proposal(ctx, kind="wait"), "rules")
        while e.phase == "branch":
            ctx = e.prepare_step()
            e.commit_decision(ctx, rule_decide(ctx), "rules")
        self.assertEqual(e.phase,'finished')
        e.reset()
        self.assertEqual(e.lens_character('resident')['experiences'],[])
        self.assertEqual(e.lens_character('resident')['char']['traits']['A'],.4)

    def test_03_memory_visibility_validation_and_transfer_flag(self):
        s=load()
        s['main']['nodes'][0]['observations'][0]['holders']=['unknown']
        with self.assertRaises(EngineError): validate_scenario(s)
        s=load(); s['memory_transfer']['own_observations']=False
        e=play(Engine(s,7,'rules',log_dir=None))
        self.assertFalse(any(x['kind']=='main_observation' for x in e.lens_character('resident')['experiences']))
        self.assertTrue(any(x['type']=='observe' for x in e.log()))

    def test_04_composition_keeps_branch_separate(self):
        mainline=json.loads((ROOT/'content/mainline.json').read_text(encoding='utf-8'))
        branch=load()['branch']
        s=compose_scenario(mainline,branch,scenario_id='test_composed')
        s['characters'][0]['base_traits']['A']=0
        self.assertEqual(mainline['characters'][0]['base_traits']['A'],.7)
        self.assertEqual(s['branch']['facts'],[])


if __name__=='__main__': unittest.main()
