"""Run the ordinary game first through the established native sim65 CLI."""
from pathlib import Path
import sys
from build_game import game,setup,cells
from game_cases import CASES,snapshots
from terrain import sim65_cli
from check import output,execute
def verify(out):
    out.mkdir(parents=True)
    image,depth=sim65_cli(out)
    for key,(initial,steps) in CASES.items():
        src=game()+setup(*initial)
        want=[]
        for (pad,*_),state in zip(steps,snapshots(key)):
            src+=f'~=$1234\ngame={pad}\n'
            src+=output(*[f'@({i})' for i in range(25)],f':({depth})','~',f':({depth})')
            want.append(','.join(map(str,[*cells(*state),2,4660,1])))
        execute(out,key,src,want,image)
    execute(out,'synthetic',game()+'resolve=1,1\n'+output('@(.PHASE)','@(.EVENT)'),['2,16'],image)
    print(f'{len(CASES)} cases, {sum(len(v[1]) for v in CASES.values())} full snapshots + synthetic death priority')
if __name__=='__main__': verify(Path(sys.argv[1]))

