"""Run selected existing fixtures in the isolated tree, adapting only superseded inputs."""
from pathlib import Path
import subprocess

def fixtures(tree):
    subprocess.run(['git','apply',str(Path(__file__).with_name('sim-fixtures.patch'))],cwd=tree,check=True)
    result=[]
    for suite,names in [('sim65_frontend',['byte_parser_stack_guard_checks_each_entry_at_boundary',
                    'byte_procedure_emits_each_memory_access_in_source_order',
                    'indexed_byte_source_emits_exact_templates_in_order',
                    'byte_wait_source_traces_match_reference','fixed_failed_owner']),
                  ('sim65_backend',['fixed_store_edges']),
                  ('sim65_negative',['byte_procedure_arena_failure_precedes_later_syntax_and_runtime'])]:
        for n in names:
            p=subprocess.run(['cargo','test','--locked','--test',suite,n,'--','--ignored','--exact'],
                             cwd=tree,capture_output=True,text=True)
            assert p.returncode==0 and '1 passed; 0 failed' in p.stdout,(n,p.stdout,p.stderr)
            result.append(f'{suite}::{n}: 1 passed')
    return result

