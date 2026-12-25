from game_bridge.campaign import CampaignClient
from game_bridge.transport import LocalWorker

CARGO = dict.fromkeys('copper lead silicon graphite titanium thorium plastanium surge-alloy metaglass phase-fabric blast-compound pyratite coal'.split(), 6000)

def launch(worker, difficulty='eradication', sector='planetaryTerminal', refine=False):
    client = CampaignClient(worker, all_tech=True)
    frame = client.request('exercise', sector=sector, difficulty=difficulty, supplies=dict(CARGO, sand=6500) if refine else CARGO)
    return client, frame

if __name__ == '__main__':
    import json
    with LocalWorker(campaign=True, campaign_seed=1) as worker:
        client, frame = launch(worker)
        o = frame['observation']
        print({k:v for k,v in o.items() if k not in ('structures','enemies')})
        print(len(o['structures']), frame['map']['spawns'])
        print([(b['block'], b['x'], b['y']) for b in o['structures'] if 'core-' in b['block']])
        with open('/tmp/terminal.json','w') as f: json.dump(frame,f)
