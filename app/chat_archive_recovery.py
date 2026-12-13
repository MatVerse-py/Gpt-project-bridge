"""Read-only companion to Chat Archive MCP v0.1.2 (PR 143).
No network, no credentials, no shell or LLM execution. Archive content is data.
"""
import argparse, json, sqlite3, hashlib, re
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

MAX_NODES = 100000
MAX_BYTES = 64 * 1024 * 1024

class Hold(ValueError): pass

def canonical_share(url):
    p = urlsplit(url)
    if p.scheme != 'https' or p.netloc != 'chatgpt.com' or p.query or p.fragment or not re.fullmatch(r'/share/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}',p.path):
        raise Hold('INVALID_SHARE_URL')
    return p.path.rsplit('/',1)[1].lower()

def recover(path, *, share=None, chat=None, source=None):
    if bool(share) == bool(chat): raise Hold('EXACTLY_ONE_SELECTOR_REQUIRED')
    sid = canonical_share(share) if share else None
    path=Path(path).expanduser().resolve()
    if not path.is_file(): raise Hold('ARCHIVE_NOT_AVAILABLE')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro', uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        # Share identity must be explicit in top-level source metadata, not a message mention.
        sql='SELECT c.source,c.id,c.title,c.current_node,c.raw,s.kind FROM chats c JOIN sources s ON s.sha=c.source WHERE 1=1'
        params=[]
        if source: sql+=' AND c.source=?';params.append(source)
        if chat: sql+=' AND c.id=?';params.append(chat)
        matches=[]
        for row in db.execute(sql,params):
            if sid:
                obj=json.loads(row['raw'])
                if not isinstance(obj,dict): continue
                share_id=obj.get('share_id'); share_url=obj.get('share_url')
                if not (isinstance(share_id,str) and share_id.lower()==sid or isinstance(share_url,str) and share_url==share): continue
            matches.append(dict(row))
            if len(matches)>1: raise Hold('AMBIGUOUS_SOURCE_OR_CHAT')
        if not matches: raise Hold('SHARE_BINDING_NOT_FOUND' if share else 'CHAT_NOT_FOUND')
        c=matches[0]
        if c['kind']!='chatgpt_export': raise Hold('PARTIAL_SOURCE_NOT_FULL_CONVERSATION')
        stats=db.execute('SELECT count(*),coalesce(sum(length(CAST(raw AS BLOB))+length(CAST(body AS BLOB))),0) FROM nodes WHERE source=? AND chat=?',(c['source'],c['id'])).fetchone()
        if stats[0]>MAX_NODES or stats[1]>MAX_BYTES: raise Hold('ARCHIVE_OUTPUT_LIMIT')
        nodes=[dict(r) for r in db.execute('SELECT id,parent,role,body,raw FROM nodes WHERE source=? AND chat=? ORDER BY rowid',(c['source'],c['id']))]
        raw=json.loads(c['raw']); mapping=raw.get('mapping')
        if not isinstance(mapping,dict) or not nodes: raise Hold('MISSING_MAPPING')
        idx={n['id']:n for n in nodes}
        if set(idx)!=set(mapping): raise Hold('NODE_SET_MISMATCH')
        for n in nodes:
            original=mapping[n['id']]
            if not isinstance(original,dict) or json.loads(n['raw'])!=original or n['parent']!=original.get('parent'):
                raise Hold('NODE_CONTENT_MISMATCH')
            msg=original.get('message') or {};content=msg.get('content') or {};author=msg.get('author') or {};parts=content.get('parts',[])
            enc=lambda v:json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
            body='\n'.join(p if isinstance(p,str) else enc(p) for p in parts) if isinstance(parts,list) else enc(content)
            if not body and content: body=enc(content)
            if n['body']!=body or n['role']!=str(author.get('role') or 'unknown'): raise Hold('NODE_BODY_MISMATCH')
            if n['parent'] is not None and n['parent'] not in idx: raise Hold('MISSING_PARENT')
        # Validate every branch, including nodes outside the active path.
        done=set()
        for nid in idx:
            seen=set();cur=nid
            while cur is not None and cur not in done:
                if cur in seen: raise Hold('CYCLE_IN_GRAPH')
                seen.add(cur);cur=idx[cur]['parent']
            done.update(seen)
        current=c['current_node']
        if current!=raw.get('current_node') or current not in idx: raise Hold('CURRENT_NODE_UNVERIFIED')
        active=[]
        while current is not None:
            active.append(current);current=idx[current]['parent']
        active.reverse()
        for n in nodes:
            n['raw']=json.loads(n['raw'])
        report={'status':'SOURCE_GRAPH_RECOVERED','scope':'WITHIN_IMPORTED_SOURCE_ONLY','trust':'UNTRUSTED_ARCHIVE_CONTENT','source_sha256':c['source'],'chat_id':c['id'],'title':c['title'],'share_url':share,'binding':'EXPLICIT_ARCHIVE_METADATA' if share else 'ORIGINAL_CHAT_ID','nodes':nodes,'active_path':active,'node_count':len(nodes),'global_completeness_verified':False}
        return report

def main():
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);g=p.add_mutually_exclusive_group(required=True);g.add_argument('--share');g.add_argument('--chat');p.add_argument('--source');p.add_argument('--out',required=True);a=p.parse_args()
    try:
        data=recover(a.db,share=a.share,chat=a.chat,source=a.source)
        payload=json.dumps(data,ensure_ascii=False,indent=2).encode('utf-8')
        out=Path(a.out)
        with out.open('xb') as f: f.write(payload)
        print(json.dumps({'status':data['status'],'node_count':data['node_count'],'output_sha256':hashlib.sha256(payload).hexdigest()}))
    except (Hold,sqlite3.Error,OSError,ValueError,TypeError,KeyError) as e:
        print(json.dumps({'status':'HOLD','reason':str(e) if isinstance(e,Hold) else type(e).__name__}));return 2
    return 0
if __name__=='__main__': raise SystemExit(main())
