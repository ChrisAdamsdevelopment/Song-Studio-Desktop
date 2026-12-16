"""Read-only replay. Keep these pins under separate reviewer control for real use."""
import json
import sys
import time
from pathlib import Path
from method_transfer import LABEL, TASK, sha
from songwriter_readiness import evaluate_method

PINS = {
    'retained': (LABEL,'0db7ef43cbc9ce68fa49428ae616af5228bf0f0585edb4648670d7c97690ee35',
                 '4b6c4f0fcef1d05fe7011d76cbc3825d99b04d7a9d2c95b9b8449551853eaca6'),
    'transfer': (TASK,'7b30fd62e92ca7c1eec51382729d9bae9ee957066f99399d456441bbe615ba30',
                 'a67a75e3c4c0bf82fc1b715b9e3e2d7088bd597b4fa0c1d2cd89e268a8eeab56')
}
SHOTS = {
    'style-desktop':'59973aee2bd226505e14346c151c8e8e8c214bd9527983b5edb521c46f25899c',
    'style-phone':'bf3e8fa5fc15c63fca54e510be049cff92e210a7962f977784db98447cf52289',
    'new-desktop':'921489879da3afe39dff3c3c5de8df05999837f9fa482ac9199f8cc6471bca88',
    'new-phone':'cd9a458923646ff814ecf24c2ccb95eb4bf1df7d9e7797589a285760ab364375'
}


def replay(folder):
    for name,pin in SHOTS.items():
        if sha((folder/(name+'.png')).read_bytes())!=pin:
            raise ValueError('render changed: '+name)
    results={}
    for name,(task,pin,review_pin) in PINS.items():
        record=json.loads((folder/(name+'.json')).read_bytes())
        review=json.loads((folder/(name+'-review.json')).read_bytes())
        results[name]=evaluate_method(task,record,pin,review,review_pin,int(time.time()),
                                      original=folder.parent/'SWE-copy-execution-581039a-v1')
    return results


if __name__=='__main__':
    print(json.dumps(replay(Path(sys.argv[1])),indent=2))
