"""Integration smoke test with actual local WebSocket connections and HTTP page."""
import asyncio
import json
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path
from urllib.request import urlopen
from websockets.asyncio.client import connect

ROOT=Path(__file__).resolve().parent
PORT=18765

class Integration(unittest.IsolatedAsyncioTestCase):
 async def test_live_tournament_connections(self):
  env={**os.environ,'ADMIN_PASSWORD':'test-local-secret','PORT':str(PORT)}
  server=subprocess.Popen([sys.executable,'server.py','--host','127.0.0.1','--port',str(PORT)],cwd=ROOT,env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
  try:
   for _ in range(80):
    try:
     data=await asyncio.to_thread(lambda:urlopen(f'http://127.0.0.1:{PORT}/',timeout=.3).read())
     if b'Tournament standings' in data:break
    except Exception:await asyncio.sleep(.1)
   else:self.fail('server not ready')
   async with connect(f'ws://127.0.0.1:{PORT}/admin-ws') as admin:
    await admin.send(json.dumps({'type':'auth','password':'test-local-secret'}))
    msg=json.loads(await admin.recv());self.assertEqual(msg['type'],'admin_state')
    await admin.send(json.dumps({'type':'configure','random_bots':0}))
    msg=json.loads(await admin.recv());self.assertEqual(msg['type'],'admin_state')
    sockets=[]
    try:
     for i in range(1,5):
      ws=await connect(f'ws://127.0.0.1:{PORT}/play')
      await ws.send(json.dumps({'type':'join','role':'bot','name':f'Student {i}'}))
      join=json.loads(await ws.recv())
      self.assertEqual(join['type'],'welcome')
      self.assertEqual(join['player_id'],i)
      sockets.append(ws)
     from test_tournament import make_game
     await admin.send(json.dumps({'type':'tournament_set','games':[make_game('ffa',duration=1),make_game('ffa',ids=(1,4),duration=1)]}))
     for _ in range(15):
      msg=json.loads(await asyncio.wait_for(admin.recv(),2))
      if msg.get('type')=='admin_state' and len(msg.get('tournament_games',[]))==2:break
     self.assertEqual(len(msg['tournament_games']),2)
     await admin.send(json.dumps({'type':'tournament_start'}))
     for _ in range(15):
      msg=json.loads(await asyncio.wait_for(admin.recv(),2))
      if msg.get('type')=='admin_state' and msg['tournament']['phase']=='playing':break
     self.assertEqual(msg['tournament']['phase'],'playing')
     self.assertEqual(len(msg['players']),4)
     self.assertNotIn('map',json.dumps(msg['tournament']))
     # Student connections stay usable after the first game; no reconnect.
     await asyncio.sleep(1.4)
     await admin.send(json.dumps({'type':'tournament_pause'}))
     for _ in range(30):
      msg=json.loads(await asyncio.wait_for(admin.recv(),2))
      if msg.get('type')=='admin_state' and msg['tournament']['phase']=='intermission' and msg['tournament']['paused']:break
     self.assertEqual(msg['tournament']['phase'],'intermission')
     for ws in sockets:
      await ws.send(json.dumps({'type':'move','direction':'none'}))
      self.assertFalse(ws.closed if hasattr(ws,'closed') else ws.state.name=='CLOSED')
    finally:
     await asyncio.gather(*(ws.close() for ws in sockets),return_exceptions=True)
  finally:
   server.terminate()
   try:server.wait(timeout=4)
   except subprocess.TimeoutExpired:server.kill()

if __name__=='__main__':unittest.main()
