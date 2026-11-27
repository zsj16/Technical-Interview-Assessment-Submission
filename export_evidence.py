"""Export this project's visible conversation and tool chronology; no private instructions/reasoning."""
import argparse
import csv
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
SESSION = '01a21873-3dd1-7c43-bfec-8e17b5b3f1f4'
DEFAULT = Path.home()/'.codex'/'sessions'/'2026'/'11'/'26'/f'rollout-2026-11-26T23-22-15-{SESSION}.jsonl'


def export(source):
    records=[]
    model='unknown'
    started=''
    ended=''
    for line in source.read_text(encoding='utf-8').splitlines():
        try:
            record=json.loads(line)
        except json.JSONDecodeError:
            continue  # An active log may have an incomplete last line.
        payload=record.get('payload',{})
        ended=record.get('timestamp',ended)
        if record.get('type')=='session_meta':
            if payload.get('id')!=SESSION:
                raise ValueError('Refusing to export an unrelated session')
            started=payload.get('timestamp',record.get('timestamp',''))
        elif record.get('type')=='turn_context':
            model=payload.get('model',model)
        elif record.get('type')=='response_item':
            kind=payload.get('type','')
            if kind=='message':
                role=payload.get('role')
                channel=payload.get('channel')
                if role=='user' or (role=='assistant' and channel in ('commentary','final',None)):
                    records.append(record)
            elif kind in ('function_call','function_call_output','custom_tool_call','custom_tool_call_output','web_search_call'):
                records.append(record)
    if not started or not records:
        raise RuntimeError('No matching session chronology found')
    dest=ROOT/'ai'/'sessions'/'current-session.jsonl'
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')
    commits=subprocess.check_output(['git','log','--format=%h','--reverse'],cwd=ROOT,text=True).split()
    with (ROOT/'ai'/'session-index.csv').open('w',newline='',encoding='utf-8') as f:
        writer=csv.writer(f)
        writer.writerow(['session_id','tool','model','started_at','ended_at','export_file','purpose','related_commits'])
        writer.writerow([SESSION,'Codex Desktop',model,started,ended,'ai/sessions/current-session.jsonl','AI-assisted implementation and verification; ended_at is export cutoff',' '.join(commits)])
    print(f'Exported {len(records)} records; UTC cutoff {ended}')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--source',type=Path,default=DEFAULT)
    export(parser.parse_args().source)
