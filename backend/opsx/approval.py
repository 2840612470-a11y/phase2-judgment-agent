"""Interactive, single-stage decisions. No headless approval switch or automatic Git operations."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import gate
from gate import require

LABEL = {'pass':'验证通过', 'approve':'自评通过', 'fail':'验证失败', 'reject':'自评驳回', 'reopen':'重新打开'}


def require_stage_policy(stage, auto):
    """CLI 入口的阶段策略：本人阶段走 approval.py，自动阶段走 auto_check.py。"""
    if auto:
        require(stage not in gate.MANUAL_STAGES, '本人确认阶段不能自动留痕，请使用 approval.py')
    else:
        require(stage in gate.MANUAL_STAGES, '自动检查阶段请用 auto_check.py，不要本人弹窗')


def interpret(message):
    require(0 < len(message) <= 1600 and message.isprintable(), '请输入单行本人意见，最多1600字')
    text = message.strip().rstrip('。！!')
    require(not re.search(r'全部通过|全部同意|所有阶段|剩余阶段|后续阶段|批量|代签|代批|跳过|自动批准|[?？]|如果|假设|示例|模拟|不要|别推进|别记录|别提交|还没|没有核对|未核对|没验证|没评审', text), '不能批量、假设或代签')
    # Decisions must be separate clauses. Never infer approval from sentiment.
    clauses = [c.strip() for c in re.split(r'[，,。；;：:]', text) if c.strip()]
    actions, reasons = [], []
    for clause in clauses:
        c = re.sub(r'^(?:我本人|本人|我)?(?:确认)?(?:本阶段|当前阶段)?', '', clause)
        if c in ('验证通过','自验通过','验证已通过'):
            actions.append('pass')
        elif c in ('自评通过','评审通过','自评已通过','评审已通过'):
            actions.append('approve')
        elif c in ('验证失败','验证不通过','自验失败','验证未通过'):
            actions.append('fail')
        elif c in ('评审驳回','自评驳回','评审不通过','自评不通过','驳回'):
            actions.append('reject')
        elif c in ('重新打开','重新打开本阶段','退回重做','重新打开该阶段'):
            actions.append('reopen')
        elif c not in ('继续','进入下一阶段','同意进入下一阶段','同意继续'):
            reasons.append(clause)
    require(not any(re.search(r'通过|批准|同意|代替|驳回|重新打开|["“”]|下一阶段|所有环节|跳级',r) for r in reasons), '请把决定和实际依据分开，不能包含其他审批指令')
    require(actions in (['pass'], ['approve'], ['pass','approve'], ['fail'], ['reject'], ['reopen']), '请明确单阶段验证或评审结论，不允许矛盾或重复决定')
    require(any(len(r) >= 4 and r not in ('填写实际验证结论','填写本人独立判断和依据') for r in reasons), '缺少实际判断依据')
    if 'approve' in actions or 'pass' in actions:
        require(not re.search(r'不通过|未通过|拒绝|驳回|不同意|暂缓|不批准|尚未|未验证|未评审|不确认|取消|失败|待定|仅验证|不能通过|不予|不认可|暂不|先不', text), '意见有保留或冲突，请澄清')
    return actions


def git(*args):
    return subprocess.check_output(['git',*args], cwd=gate.ROOT, text=True).strip()


def snapshot(name, stage, evidence, actor):
    branch = git('branch','--show-current')
    require(branch in [prefix+'/'+name for prefix in ('feat','fix','refactor')], '仅限匹配需求的独立分支')
    require(git('config','user.email').lower() == actor and '@' in actor, 'Git 邮箱不符')
    head = git('rev-parse','HEAD')
    status = git('status','--porcelain','--untracked-files=normal','--','.',':(exclude)'+(gate.HERE/'records'/f'{name}.jsonl').relative_to(gate.ROOT).as_posix())
    require(all(line[1:2] == ' ' for line in status.splitlines()), '仅允许已暂存改动，请暂存产物并保持工作树干净')
    path = gate.ROOT / evidence
    require(path.resolve().is_relative_to(gate.ROOT.resolve()) and path.is_file() and path.stat().st_size, '证据需为仓库内非空文件')
    require(path.resolve()==path and path.relative_to(gate.ROOT).as_posix()==evidence and evidence.isprintable(), '证据仅允许规范相对路径')
    module = gate.HERE.parent.name
    local = evidence
    base = 'openspec/changes/'+name+'/'
    rules = {'explore':base+'explore.md', 'proposal':base+'proposal.md', 'design':base+'design.md', 'tasks':base+'tasks.md',
             'specs':base+r'specs/[^/]+/spec\.md', 'write-plan':r'docs/superpowers/plans/\d{4}-\d\d-\d\d-'+name+r'(?:-tasks-\d+-\d+)?\.md',
             'executing-plans':r'(?:'+module+r'/(?:app|packages|tests)/.+|'+base+r'(?:tasks|implementation)\.md)',
             'verify':base+r'(?:verify|verification)\.md', 'archive':r'openspec/changes/archive/\d{4}-\d\d-\d\d-'+name+r'/tasks\.md'}
    require(re.fullmatch(rules[stage], local), '证据路径与本需求阶段不匹配')
    try:
        raw = subprocess.check_output(['git','show',':'+evidence],cwd=gate.ROOT)
    except subprocess.CalledProcessError as exc:
        raise ValueError('证据需先暂存或提交') from exc
    require(raw.strip() and raw==path.read_bytes(), '证据为空或与暂存内容不一致')
    return branch, head, hashlib.sha256(raw).hexdigest()


def confirm(summary):
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    try:
        return messagebox.askyesno('OPSX｜本人确认（仅当前决定）',summary+'\n\n原话将写入仓库，确认不含敏感信息并由本人作出？',default='no',parent=root)
    finally:
        root.destroy()


def apply(name, stage, evidence, message, source, request_id, reviewed, auto=False):
    require(re.fullmatch(r'jf-[a-z0-9]+(?:-[a-z0-9]+)*', name) and stage in gate.STEPS, '需求名或阶段无效')
    require(re.fullmatch(r'[a-zA-Z0-9_.:-]{8,128}',request_id), '缺少有效请求编号')
    # 阶段策略由 CLI 入口把关：approval.py 仅本人阶段，auto_check.py 仅自动阶段。
    # apply 作为共享内核不强制阶段，便于复用校验与原子写入逻辑。
    actions = ['pass', 'approve'] if auto else interpret(message)
    actor = git('config','user.email').lower()
    folder = gate.HERE/'records'
    path = folder/(name+'.jsonl')
    require(not folder.is_symlink() and not path.is_symlink(), '留痕目录或文件不能是软链接')
    before = path.read_bytes() if path.exists() else b''
    rows = [json.loads(line) for line in before.splitlines()]
    current, pending = gate.replay(rows)
    old = [r for r in rows if r.get('requestId')==request_id]
    if old:
        require([r['action'] for r in old]==actions and all(r['commit']==reviewed and r['actor']==actor and r['stage']==stage and r['originalMessage']==message and r['evidence']==evidence and r['approvalSource']==source for r in old), '请求编号冲突')
        print('同一请求已记录，未重复写入')
        return
    require(stage==current or actions==['reopen'], '当前阶段不匹配，不能跳级')
    state = snapshot(name, stage, evidence, actor)
    branch, head, digest = state
    require(reviewed == head, '展示版本已变化，请重新展示材料并征求本人意见')
    if pending and actions==['approve']:
        last = rows[-1]
        require(last.get('artifactHash')==digest and last['evidence']==evidence, '验证后证据变化，请先驳回或重新打开')
        require(not git('diff','--name-only',last['commit'],head,'--','.',':(exclude)'+path.relative_to(gate.ROOT).as_posix()), '验证后产物变化，请重新验证')
    note = '自动检查通过：证据已提交且内容一致' if auto else message
    entries = [dict(changeId=name, stage=stage, action=a, note=note, originalMessage=message,
                    actor=actor, commit=head, evidence=evidence, artifactHash=digest,
                    approvalSource=source, requestId=request_id,
                    confirmation='auto-check' if auto else 'local-dialog',
                    time=datetime.now(timezone.utc).isoformat()) for a in actions]
    gate.replay(rows+entries)
    summary = f'{branch} · {head[:12]}\n{actor} · {source}\n阶段：{stage}　决定：'+ ' + '.join(LABEL[a] for a in actions)+f'\n证据：{evidence}\nSHA256：{digest}\n\n原话：{message}'
    if auto:
        require(not pending, '该阶段已有待自评记录，请刷新状态')
    else:
        require(confirm(summary), '本人取消，未写入')
    if not folder.is_dir():
        folder.mkdir(exist_ok=True)
    lock = Path(git('rev-parse','--absolute-git-dir'))/('opsx-'+name+'.lock')
    tmp = None
    try:
        with lock.open('x'):
            require(not folder.is_symlink(), '留痕目录发生变化')
            require((path.read_bytes() if path.exists() else b'')==before and not path.is_symlink(), '记录变化，请刷新')
            require(snapshot(name,stage,evidence,actor)==state, '批准期间版本变化，请刷新')
            stamp = datetime.now(timezone.utc).isoformat()
            with tempfile.NamedTemporaryFile(dir=folder,delete=False) as out:
                tmp = Path(out.name)
                out.write(before + (b'\n' if before and not before.endswith(b'\n') else b''))
                for entry in entries:
                    out.write((json.dumps(dict(entry,time=stamp),ensure_ascii=False)+'\n').encode())
                out.flush()
                os.fsync(out.fileno())
            os.replace(tmp,path)
    finally:
        try:
            if tmp is not None:
                tmp.unlink(missing_ok=True)
        finally:
            lock.unlink(missing_ok=True)
    print('已留痕',stage,actions,request_id)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description='从标准输入接收本人原话，弹窗确认后记录；不可自动确认')
    parser.add_argument('name')
    parser.add_argument('stage',choices=gate.STEPS)
    parser.add_argument('evidence')
    parser.add_argument('source',choices=['CodeBuddy','ClaudeCode','Codex','WorkBuddy','Local'])
    parser.add_argument('request_id')
    parser.add_argument('reviewed',help='向本人展示材料时保存的完整 Git 提交哈希')
    args = parser.parse_args()
    try:
        require_stage_policy(args.stage, False)
        apply(**vars(args), message=sys.stdin.read().removesuffix('\n'))
        gate.main([args.name,'status'])
    except Exception as error:
        sys.exit('OPSX 审批未完成：'+str(error))
