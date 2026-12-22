"""自动检查留痕。仓库根目录运行 python3 backend/opsx/auto_check.py。
用法: auto_check.py <变更名> <阶段> <证据路径> <客户端> <请求ID>。
仅用于 design/verify 之外的阶段：校验证据已提交且与工作树一致后写 pass+approve，不弹窗。
证据未提交、版本变化、阶段不符或已有待自评记录时拒绝。
"""
import argparse
import sys

import approval
import gate

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description='自动检查阶段留痕；本人确认阶段请用 approval.py')
    parser.add_argument('name')
    parser.add_argument('stage', choices=gate.STEPS)
    parser.add_argument('evidence')
    parser.add_argument('source', choices=['CodeBuddy', 'ClaudeCode', 'Codex', 'WorkBuddy', 'Local'])
    parser.add_argument('request_id')
    args = parser.parse_args()
    try:
        approval.require_stage_policy(args.stage, True)
        head = approval.git('rev-parse', 'HEAD')
        approval.apply(args.name, args.stage, args.evidence, '自动检查：证据已提交且内容一致',
                       args.source, args.request_id, head, auto=True)
        gate.main([args.name, 'status'])
    except Exception as error:
        sys.exit('OPSX 自动检查未通过: ' + str(error))
