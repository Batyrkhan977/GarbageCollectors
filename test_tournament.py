import unittest
from pathlib import Path
from server import Competition
ROOT=Path(__file__).resolve().parent

def make_game(mode='ffa',ids=(1,2,3,4),duration=2,red=(1,3),garbage=None):
    rows=[list('0'*7) for _ in range(6)]
    rows[2][3]='2'
    if garbage is not None:
        rows[2][3]='0'
        for x,y in garbage:rows[y][x]='2'
    return dict(name=f'Test {mode}',mode=mode,players=list(ids),red=list(red) if mode=='2v2' else [],
                duration_seconds=duration,tps=5,spawn_seconds=120,max_garbage=20,
                map='\n'.join(''.join(row) for row in rows),start_positions=[[0,0],[6,0],[0,5],[6,5]])

class TourneyTest(unittest.TestCase):
 def setup(self):
  g=Competition(ROOT/'map.txt')
  g.configure({'random_bots':0})
  ws=[object() for _ in range(4)]
  players=[g.join(w,{'role':'bot','name':f'Student {i}'}) for i,w in enumerate(ws,1)]
  return g,ws,players
 def test_requires_four_and_keeps_websockets(self):
  g=Competition(ROOT/'map.txt');g.configure({'random_bots':0})
  g.set_tournament([make_game()])
  with self.assertRaisesRegex(ValueError,'four students'):g.start_tournament()
  g,ws,players=self.setup();g.set_tournament([make_game(),make_game()]);g.start_tournament()
  first_uid=[p.uid for p in players]
  for _ in range(10):g.advance()
  self.assertTrue(g.finished);g.finish_tournament_game()
  self.assertEqual(g.tournament_phase,'intermission')
  self.assertEqual(set(g.connections),set(ws))
  g.advance_intermission(30)
  self.assertEqual(g.tournament_phase,'playing');self.assertTrue(g.running)
  self.assertEqual([p.uid for p in g._active()],first_uid)
  self.assertEqual(g.tournament_index,1)
  for _ in range(10):g.advance()
  g.finish_tournament_game()
  self.assertEqual(g.tournament_phase,'completed')
  self.assertEqual(set(g.connections),set(ws))
 def test_ffa_four_points_and_different_map(self):
  g,ws,ps=self.setup();a=make_game();b=make_game()
  b['map']=b['map'].replace('0002000','0020000');b['tps']=12
  g.set_tournament([a,b]);g.start_tournament()
  for p,score in zip(ps,[2,6,3,1]):p.score=score
  g.finished=True;g.running=False;g.finish_tournament_game()
  self.assertEqual(g.tournament_points,{1:1,2:3,3:2,4:0})
  g.advance_intermission(30)
  self.assertEqual(g.tps,12)
  self.assertIn((2,2),g.initial_garbage)
 def test_ffa_one_vs_one_and_no_idle_for_bench(self):
  g,ws,ps=self.setup();g.set_tournament([make_game(ids=(2,4))]);g.start_tournament()
  self.assertEqual(g.tournament_selected,{2,4})
  for _ in range(4):g.advance()
  self.assertEqual(ps[0].idle_ticks,0)
  self.assertEqual(ps[2].idle_ticks,0)
  ps[1].score=7;ps[3].score=7
  g.finished=True;g.running=False;g.finish_tournament_game()
  self.assertEqual(g.tournament_points,{1:0,2:1,3:0,4:1})
 def test_two_vs_two_red_choices_and_scoring(self):
  g,ws,ps=self.setup();g.set_tournament([make_game(mode='2v2',red=(2,4))]);g.start_tournament()
  self.assertEqual([p.team for p in ps],['blue','red','blue','red'])
  for p,n in zip(ps,[1,6,1,6]):p.score=n
  g.finished=True;g.running=False;g.finish_tournament_game()
  self.assertEqual(g.tournament_points,{1:0,2:3,3:0,4:3})
  g2,ws2,ps2=self.setup();g2.set_tournament([make_game(mode='2v2',red=(1,4))]);g2.start_tournament()
  for p in ps2:p.score=1
  g2.finished=True;g2.running=False;g2.finish_tournament_game()
  self.assertEqual(g2.tournament_points,{1:1,2:1,3:1,4:1})
 def test_time_attack_two_and_timeout(self):
  g,ws,ps=self.setup();g.set_tournament([make_game(mode='time_attack',ids=(1,3),duration=1)]);g.start_tournament()
  self.assertEqual(len(g.turn_order),2)
  for _ in range(12):g.advance()
  self.assertTrue(g.finished)
  g.finish_tournament_game()
  self.assertEqual(g.tournament_points[1],1)
  self.assertEqual(g.tournament_points[3],1)
 def test_reconnect_mid_tournament_same_id(self):
  g,ws,ps=self.setup();g.set_tournament([make_game()]);g.start_tournament()
  token=ps[2].token
  g.disconnect(ws[2]);self.assertEqual(ps[2].id,3)
  with self.assertRaisesRegex(ValueError,'registered bots'):g.join(object(),{'role':'bot','name':'outsider'})
  q=g.join(object(),{'role':'bot','name':'Student 3','resume_token':token})
  self.assertEqual(q.id,3)
 def test_public_wall_secrecy(self):
  g,ws,ps=self.setup();g.set_tournament([make_game(),make_game()]);g.start_tournament()
  state=g.public_state()
  self.assertNotIn('map',str(state))
  self.assertNotIn('walls',str(state))
  self.assertEqual(len(state['tournament']['schedule']),2)
  self.assertNotIn('map',str(state['tournament']))
 def test_invalid_teams_and_roster(self):
  g,_,_=self.setup()
  for bad in [make_game(mode='2v2',red=(1,)),make_game(mode='ffa',ids=(1,2,3)),make_game(mode='ffa',ids=(1,1))]:
   with self.assertRaises(ValueError):g.set_tournament([bad])

if __name__=='__main__':unittest.main()
