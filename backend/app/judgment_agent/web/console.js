(() => {
  const css = add(
    document.head,
    "style",
    `body{background:#f2f5f7;color:#182e40}header{position:fixed;inset:0 auto 0 0;width:184px;display:block;background:#102b3c;color:white;padding:25px 14px;overflow:auto}header strong{display:block;margin:0 8px 26px}header nav{display:block}header small{display:block;color:#a9c4cc;margin:38px 9px}nav button{display:block;text-align:left;width:100%;background:none;color:#c2d4de;border:0;border-radius:6px;padding:12px;margin:5px 0}nav button[aria-current=true]{background:#127867;color:white}main{margin-left:184px;padding:22px 2.4%;max-width:1700px}.bar{margin-bottom:12px}article{grid-template-columns:minmax(284px,32%) minmax(0,1fr)}aside,section{height:calc(100vh - 148px)}.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}.tabs button{font-size:13px}.tabs .primary,.primary{background:#087764;color:white}.line{display:grid;grid-template-columns:minmax(105px,30%) 1fr;gap:12px;padding:9px 0;border-bottom:1px solid #e7ecef;overflow-wrap:anywhere}.line>span:first-child{color:#587084}.line>*{min-width:0}.line .line{grid-template-columns:38% 1fr}input,select,textarea{font:inherit;padding:8px;width:100%;box-sizing:border-box;border:1px solid #cdd9dd;border-radius:6px;background:white;color:#173349}.badtext,#error{color:#ae3529}.node{margin:3px 0;overflow-wrap:anywhere}.node small{color:#516e7b}h3{color:#0f7469;border-left:3px solid #27a58a;padding-left:8px}details{background:#f6f8fa}summary{font-weight:600}.topline{display:flex;gap:6px;flex-wrap:wrap;margin:12px 0}.topline button{font-size:13px}.sub{font-size:12px;color:#657b89}section h2{margin-bottom:6px}section details details{background:white}aside select{margin-bottom:10px}.kpi{padding:12px 16px;background:#edf6f5;border-radius:8px;min-width:108px}.kpi b{display:block;font-size:24px}button:focus-visible{outline:2px solid teal}@media(max-width:900px){header{position:static;width:auto;display:flex;padding:8px;flex-wrap:wrap}header strong{margin:0}header nav{display:flex;flex-wrap:wrap}header nav button{width:auto;padding:8px}main{margin:0}article{grid-template-columns:1fr}aside{height:33vh}section{height:auto}}`,
  );
  add(document.head,'style',`.node[aria-current=true]{background:#e1f4ef;box-shadow:inset 3px 0 #087764}.node.busy small{color:#0268b1;font-weight:bold}.node.busy small:before{content:'';display:inline-block;width:8px;height:8px;background:currentColor;border-radius:50%;margin-right:6px;animation:pulse 1s infinite alternate}@keyframes pulse{to{opacity:.25}}.runTabs{position:sticky;top:0;background:white;z-index:2;padding:8px 0}.runTabs button{flex:auto;padding:8px 6px}.node.good small{color:#087764}.node.bad small{color:#ae3529}#detail pre{max-height:58vh;overflow:auto;white-space:pre-wrap}#tree .historyRow{display:block;width:100%;text-align:left;margin:4px 0;font-size:12px}#tree .historyRow[aria-current=true]{border-color:#087764;color:#087764}`);
  const nav = document.querySelector("nav"),
    bar = document.querySelector(".bar");
  nav.replaceChildren();
  bar.replaceChildren($("title"));
  const tabs = add(bar, "div", "", "tabs");
  const groups = [
    ["流程管理", "流程编排", "版本对比", "函数目录", "执行策略"],
    ["业务联调", "接口调试", "业务规则", "业务数据"],
    ["流程执行", "发起执行", "执行队列", "执行历史", "人工审核"],
    ["运行监控", "运行概览", "模型调用", "工具与接口", "异常与重试"],
  ];
  const fields = {
    event_id: "事件编号",
    business_version: "业务版本",
    version: "版本",
    variety: "品种",
    variety_code: "品种代码",
    original: "原文",
    extraction: "建档信息",
    direction: "方向",
    direction_reason: "方向依据",
    topic: "话题",
    risk_level: "风险等级",
    risk_reason: "风险依据",
    related: "相关",
    confidence: "置信度",
    category: "分类",
    content_type: "内容类型",
    similar_events: "历史匹配",
    source: "来源",
    entities: "涉及主体",
    reason: "相关性理由",
    reading: "读数",
    report_name: "报告名称",
    relevance_dimensions: "相关维度",
    request_id: "请求号",
    flow_code: "流程",
    snapshot_id: "规则快照号",
    model_ref: "模型",
    max_model_calls: "正常请求上限",
    max_tool_calls: "工具上限",
    max_retries: "额外重试",
    step_timeout_seconds: "单步超时（秒）",
    max_steps: "步数上限",
    policy: "生效策略",
    origins: "取值来源",
    inputs: "输入字段",
    output: "输出字段",
    sources: "来源",
    binding: "绑定",
    stage: "阶段",
    module: "模块",
    stages: "阶段规则",
    matrix: "放行矩阵",
    redline: "置信度红线",
    duration_ms: "耗时（毫秒）",
    path: "接口路径",
    method: "请求方法",
    status: "状态",
    body: "请求参数",
    price_chg_7d_aft: "七日涨跌幅（%）",
    ids: "历史事件编号",
    request: "请求",
    scopes: "查询范围",
    modules: "模块",
    execution_policy: "执行策略",
    date: "日期",
    title: "标题",
    analysis: "分析",
    impact: "影响",
    tenant_id: "租户",
    judge: "理解、分类及方向",
    risk: "风险评估",
    match: "历史相似度",
    graph: "图谱分析",
    ...names,
    history_candidates: "查询同分类历史候选",
    market_history: "查询七日行情",
    graph_candidates: "查询图谱路径",
    event_judge: "事件判别",
    route: "模拟去向",
  };
  const word = (k) => (fields[k] ? fields[k] + " · " + k : k),
    fmt = (x) =>
      x == null
        ? "未采集"
        : x === true
          ? "是"
          : x === false
            ? "否"
            : x === ""
              ? "空字符串"
              : {
                  BULL: "利多 · BULL",
                  BEAR: "利空 · BEAR",
                  NEUTRAL: "中性 · NEUTRAL",
                  ok: "通过",
                  invalid: "校验失败",
                  ...labels,
                }[x] || String(x);
  const btn = (p, s, f, cl = "") => {
      let b = add(p, "button", s, cl);
      b.onclick = () => guard(f);
      return b;
    },
    guard = async (f) => {
      try {
        $("error").textContent = "";
        await f();
      } catch (e) {
        $("error").textContent = e.message;
      }
    };
  function line(p, k) {
    let l = add(p, "div", "", "line");
    add(l, "span", k);
    return add(l, "div", "");
  }
  function view(p, x) {
    if (x == null || typeof x !== "object") {
      add(p, "span", fmt(x));
      return;
    }
    if (!Object.keys(x).length) {
      add(p, "span", Array.isArray(x) ? "无记录" : "未配置", "sub");
      return;
    }
    for (let [k, v] of Object.entries(x)) {
      let title = Array.isArray(x) ? "第 " + (+k + 1) + " 项" : word(k);
      if (
        v &&
        typeof v === "object" &&
        Object.keys(v).length &&
        (!Array.isArray(v) || v.some((y) => typeof y === "object"))
      ) {
        let d = add(p, "details", "");
        add(
          d,
          "summary",
          title + (Array.isArray(v) ? " · " + v.length + " 条" : ""),
        );
        view(d, v);
      } else if(v===null)add(line(p,title),'span','已返回空值 · null','sub');
      else viewScalar(line(p, title), v);
    }
  }
  function viewScalar(p, x) {
    add(
      p,
      "span",
      Array.isArray(x)
        ? x.map(fmt).join("、") || "无记录"
        : typeof x === "object" && x
          ? "未配置"
          : fmt(x),
    );
  }
  function raw(x) {
    block("查看脱敏记录 JSON", x, true);
  }
  function input(p, k, v, fn, opts) {
    let wrap = line(p, k),
      e = add(wrap, opts ? "select" : "input", "");
    if (opts)
      for (let o of opts) {
        let a = add(e, "option", Array.isArray(o) ? o[1] : o);
        a.value = Array.isArray(o) ? o[0] : o;
      }
    e.value = v ?? "";
    e.setAttribute("aria-label", k);
    e.oninput = () => fn(e.value);
    return e;
  }
  let selected = "event-library",
    dirty = false,
    base,
    nodes,
    active,
    epoch = 0,
    period = 7,
    section = 0,
    sub = 1;
  const clear = () => {
      panel.replaceChildren();
      panel.scrollTop = 0;
    },
    changed = () => {
      dirty = true;
      $("note").textContent = "有未保存修改 · 校验后另存为新草稿，不覆盖原版";
    },
    leave = () => !dirty || confirm("放弃尚未保存的修改？");
  window.addEventListener("beforeunload", (e) => {
    if (dirty) {
      e.preventDefault();
      e.returnValue = "";
    }
  });
  const post = async (action, data) => {
    let r = await fetch("/api/flows/" + selected + "/" + action, {
      method: "POST",
      headers: {
        "X-Pilot": "v3",
        "X-Editor": document.documentElement.dataset.console,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(data),
    });
    let d = await r.json();
    if (!r.ok) throw Error(d.detail || "请求失败");
    return d;
  };
  const nodeLabel=n=>n.node_name||n.node_code;
  function nodeLinks(rows, node) {
    const fields = row => Array.isArray(row.contract?.inputs)
      ? row.contract.inputs.filter(x => typeof x === 'string' && x.length) : [];
    const key = field => field.replace(/\?$/, '');
    const output = node.contract?.output;
    const others = rows.filter(row => row !== node);
    return {
      inputs: fields(node).map(field => ({
        name: key(field), optional: field.endsWith('?'),
        sources: others.filter(row => row.contract?.output === key(field)),
      })),
      consumers: output ? others.filter(row => fields(row).some(field => key(field) === output)) : [],
    };
  }
  function javaContract(flow){
    const scope=flow.local_debug||{};
    const submit={request_id:'<每次新请求的 UUID>',tenant_id:scope.tenant_id||'<授权租户>',
      flow_code:flow.flow_code,version:flow.version,event_id:scope.event_id||'<已建档事件编号>',
      business_version:scope.business_version||'<事件版本>'};
    const accepted={run_id:'<受理后生成的运行号>',request_id:submit.request_id,status:'queued',
      flow_code:submit.flow_code,version:submit.version,flow_digest:flow.digest};
    const query={run_id:accepted.run_id,status:'<运行状态>',active_node_codes:['<当前节点编码>'],
      business_status:'<业务状态>',nodes:[{node_code:'<编码>',node_name:'<名称>',parent_code:null,
        status:'<节点状态>',started_at:null,ended_at:null,checks:[],blocked_reason:null,receipt_id:null}]};
    return {submit,accepted,query};
  }
  function nodeState(n,records,scope,busy){
    if(records[n.node_code]?.status)return records[n.node_code].status;
    if(scope&&!scope.includes(n.node_code))return '范围外';
    const selected=records[n.parent_code]?.output;
    if(n.slot==='choices'&&typeof selected==='string'&&selected!==n.node_code)return '未命中';
    return n.node_type==='Step'?(busy?'等待中':'无记录'):n.node_type;
  }
  function javaPanel(p,flow){
    const {submit,accepted,query}=javaContract(flow);
    add(p,'h3','Java 调用接口 · 契约预览');
    add(p,'p','正式服务尚未接入。以下为请求与响应格式，不会提交任务。','sub');
    const example=(box,title,data)=>{
      add(box,'strong',title);
      const pre=add(box,'pre',JSON.stringify(data,null,2));
      pre.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;user-select:text';
    };
    const create=add(p,'details','');
    add(create,'summary','① 发起流程　POST /api/v1/workflow-runs');
    add(create,'p','租户须与服务身份一致。version 指编排版本，business_version 指事件版本。同一请求重投复用原运行号，输入变化返回 409。');
    example(create,'请求体 · 尖括号为占位符',submit);
    example(create,'受理成功 · HTTP 202',accepted);
    const get=add(p,'details','');
    add(get,'summary','② 查询进度　GET /api/v1/workflow-runs/{run_id}');
    add(get,'p','使用受理返回的 run_id。当前节点可有多个，nodes 按冻结树返回全部节点。跨租户或运行不存在返回 404。');
    example(get,'响应字段 · 单节点结构示意',query);
    const prep=add(p,'details','');
    add(prep,'summary','受理准备 · 身份校验、批取规则、资源装配与冻结');
    add(prep,'p','准备阶段独立于执行节点。以下是当前草稿配置，实际冻结版本以运行记录为准。');
    add(line(prep,'编排摘要'),'code',flow.digest);
    if(flow.local_debug){
      add(line(prep,'本地规则版本'),'span',flow.local_debug.rule_version);
      add(line(prep,'规则摘要'),'code',flow.local_debug.rule_digest);
      const status=add(prep,'p','','sub');
      btn(prep,'只读检查 · 不调用模型',async()=>{
        status.textContent='正在核对建档事件与业务规则…';
        try{
          const r=await api('/api/local-business/'+encodeURIComponent(flow.flow_code)+'/'+flow.version+'/check');
          status.textContent=`只读检查通过 · ${r.event_id} / ${r.business_version} · ${r.module_nodes} 个调试节点 · ${r.stages} 个规则阶段 · 模型请求 ${r.model_calls} 次`;
        }catch(err){status.textContent='检查失败 · '+err.message;}
      });
    }
  }
  function actionGroups(actions){
    const groups=[],seen=new Map();
    for(const a of actions){
      const key=a.kind==='model'&&a.序号!=null?'model:'+a.序号+':'+(a.尝试||1):
        ['tool','http'].includes(a.kind)&&a.call_id?'tool:'+a.call_id:
        a.kind==='validation'?'validation':null;
      let group=key&&seen.get(key);
      if(!group){
        group={kind:a.kind,items:[]};
        groups.push(group);
        if(key)seen.set(key,group);
      }
      group.items.push(a);
    }
    return groups;
  }
  function jsonBox(p,label,data,open=false){
    const box=add(p,'details','');
    box.open=open;
    add(box,'summary',label);
    const pre=add(box,'pre',JSON.stringify(data,null,2));
    pre.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;user-select:text;max-height:45vh';
  }
  const folded=new Set();
  add(document.head,'style',`
    #tree .treeLine{display:flex;align-items:center;gap:3px}
    #tree .treeLine[hidden]{display:none}
    #tree .treeLine .node{min-width:0;flex:1;border-left:3px solid var(--tone);padding:8px}
    #tree .treeLine .node small{white-space:normal;overflow-wrap:anywhere;max-width:42%}
    #tree .fold{padding:3px;width:23px;flex:none;color:var(--tone);border:none;background:transparent;font-size:17px;text-align:center}
    #tree .treeLine code{display:block;color:var(--tone);font:12px/1.5 Consolas,monospace;user-select:text}
    #detail .diagnostic{background:#fff3eb;border-left:3px solid #bf4c2a;padding:10px 14px;color:#853413}
    #detail .traceRow{margin:6px 0;padding:7px 10px;background:#f2f6f8;overflow-wrap:anywhere}
  `);
  function treeRows(rows,click,states={}){
    const root=add(tree,'div',''),controls=add(root,'div','','topline');
    const prefix=section+'/'+selected+'/',lines=new Map(),parents=new Set(rows.map(n=>n.parent_code));
    const refresh=()=>{
      for(const [key,{row,parent,toggle}] of lines){
        const closed=folded.has(prefix+key);
        row.hidden=parent!=null&&(lines.get(parent)?.row.hidden||folded.has(prefix+parent));
        if(toggle){
          toggle.textContent=closed?'▸':'▾';
          toggle.setAttribute('aria-expanded',String(!closed));
        }
      }
    };
    root.reveal=key=>{
      let p=lines.get(key)?.parent;
      while(p!=null){folded.delete(prefix+p);p=lines.get(p)?.parent;}
      refresh();
      for(const [code,item] of lines)item.button.setAttribute('aria-current',String(code===key));
    };
    for(const [label,close] of [['展开全部节点',false],['收起子节点',true]]){
      btn(controls,label,()=>{
        for(const k of parents)if(k!=null)close?folded.add(prefix+k):folded.delete(prefix+k);
        refresh();
      });
    }
    function draw(parent,depth){
      const children=rows.filter(n=>n.parent_code===parent)
        .sort((a,b)=>Number(a.slot==='else_steps')-Number(b.slot==='else_steps')||a.position-b.position);
      for(const n of children){
        const k=n.node_code,item=add(root,'div','','treeLine');
        item.style.setProperty('--tone',['#18639a','#087664','#8752a1'][depth%3]);
        item.style.paddingLeft=Math.min(depth*15,80)+'px';
        const toggle=parents.has(k)?btn(item,'▾',()=>{
          if(folded.has(prefix+k))folded.delete(prefix+k);else folded.add(prefix+k);
          refresh();
        },'fold'):null;
        if(toggle)toggle.setAttribute('aria-label','切换子节点 · '+nodeLabel(n));
        else add(item,'span','·','fold');
        const status=states[k];
        const b=btn(item,'',()=>{root.reveal(k);return click(n)},'node '+(status==='completed'?'good':['failed','调用未确认'].includes(status)?'bad':''));
        lines.set(k,{row:item,button:b,parent,toggle});
        b.title=k;
        const name=add(b,'span',(n.slot==='else_steps'?'否则 · ':'')+nodeLabel(n));
        name.style.cssText='min-width:0;text-align:left;overflow-wrap:anywhere';
        add(name,'code',(depth+1)+'级 · '+k);
        b.classList.toggle('busy',status==='running');
        add(b,'small',status?fmt(status):n.position+' ｜ '+n.node_type);
        draw(k,depth+1);
      }
    }
    draw(null,0);
    refresh();
    return root;
  }
  function diff(before, after) {
    let all = new Set([...before, ...after].map((n) => n.node_code)),
      out = {};
    for (let k of all) {
      let a = before.find((n) => n.node_code === k),
        b = after.find((n) => n.node_code === k);
      if (!a || !b) {
        out[k] = a ? "移除" : "新增";
        continue;
      }
      for (let f of Object.keys(a))
        if (pretty(a[f]) !== pretty(b[f]))
          out[k + " · " + f] = { 原值: a[f], 新值: b[f] };
    }
    return out;
  }
  const cnClock = new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
  });
  const stamp = (t) =>
    t == null
      ? "—"
      : cnClock
          .format(new Date(typeof t === "number" ? t * 1000 : t))
          .replaceAll("/", "-");
  function times(r) {
    const secs =
      r.completed_at != null && r.created_at != null
        ? r.completed_at - r.created_at
        : null;
    return [
      `发起 ${stamp(r.created_at)}`,
      `开始 ${stamp(r.started_at)}`,
      `结束 ${stamp(r.completed_at)}` +
        (secs == null ? "" : ` · 共 ${Number(Number(secs).toFixed(1))} 秒`),
    ];
  }
  async function flows(ticket) {
    const launch = section === 2;
    let list = await api(launch ? "/api/flows?latest_only=true" : "/api/flows");
    if (ticket !== epoch) return;
    if (!list.length) throw Error("暂无可用流程");
    const current =
      list.find((r) => r.flow_code === selected.split("/")[0]) || list[0];
    if (launch || !list.some(r=>r.flow_code+'/'+r.version===selected)) selected = current.flow_code + "/" + current.version;
    let sel = add(tree, "select", "");
    sel.setAttribute("aria-label", "选择流程与版本");
    for (let r of list) {
      let o = add(
        sel,
        "option",
        launch
          ? `${r.flow_name.replace(/\s+V\d+\.\d+$/i, "")} · 最新 V${r.version}`
          : `${r.flow_name} · V${r.version} · ${fmt(r.status)}`,
      );
      o.value = r.flow_code + "/" + r.version;
    }
    sel.value = selected;
    sel.onchange = () => {
      if (!leave()) {
        sel.value = selected;
        return;
      }
      dirty = false;
      selected = sel.value;
      open(section, sub);
    };
    let data = await api("/api/flows/" + selected);
    if (ticket !== epoch) return;
    base = data;
    nodes = structuredClone(data.nodes);
    $("note").textContent =
      `${selected} · ${nodes.length} 个节点 · ${fmt(data.status)} · 不覆盖原版本`;
    if (section === 2) {
      if (data.latest !== current.version) throw Error("已有更新版本，请刷新");
      add(
        panel,
        "h2",
        `${data.flow_name.replace(/\s+V\d+\.\d+$/i, "")} · 最新版 V${current.version}`,
      );
      add(
        panel,
        "p",
        `版本创建：${stamp(current.created_at)}（北京时间）`,
        "sub",
      );
      const clock = add(panel, "p", "");
      const tick = () => {
        if (!clock.isConnected) return;
        clock.textContent =
          "当前时间：" + stamp(Date.now() / 1000) + "（北京时间）";
        setTimeout(tick, 1000);
      };
      tick();
      $("note").textContent = `完整编排 · ${nodes.length} 个节点 ｜ 点击节点查看参数和交接`;
      javaPanel(panel,{...data,flow_code:current.flow_code,version:current.version});
      if(data.local_debug){
        const scope=data.local_debug;
        add(panel,'p',`真实模型 · ${scope.model} ｜ 建档事件 ${scope.event_id} / ${scope.business_version}`,'accent');
        add(panel,'p',`本机业务服务 · 仅调试授权模块${scope.model_limit?'，最多 '+scope.model_limit+' 次模型请求（含重试）':''}。只保存调试记录，不建任务、不创建审核工单。`,'sub');
        const status=add(panel,'p','','sub');
        const debug=btn(panel,'发起真实模型调试 · 收费',async()=>{
          const storageKey='debug-pending:'+scope.rule_digest+':'+data.digest;
          let id=sessionStorage.getItem(storageKey);
          if(!id){
            if(!confirm(`${scope.flow_code} V${scope.version} · ${scope.event_id} / ${scope.business_version}\n调用 ${scope.model}，含重试合计最多 ${scope.model_limit} 次，按实际请求计费。确认发起？`))return;
            id=crypto.randomUUID(); sessionStorage.setItem(storageKey,id);
          }else if(!confirm('按原请求号继续提交或查询；如上次未送达将发起收费调试。是否继续？'))return;
          debug.disabled=true;status.textContent='正在调用真实模型，可在执行历史查看进度。';
          try{
            const res=await fetch('/api/local-debug/runs',{method:'POST',headers:{'X-Pilot':'v3','X-Editor':document.documentElement.dataset.console,'Content-Type':'application/json'},body:JSON.stringify({...scope,digest:data.digest,request_id:id,confirmed:true})});
            const run=await res.json();
            if(!res.ok)throw Error(run.detail||'提交未确认，请查看执行历史');
            sessionStorage.removeItem(storageKey);
            if(ticket===epoch)open(2,3,run.id);
          }finally{debug.disabled=false;status.textContent='';}
        },'primary');
      }
      if(data.executable)btn(panel,'开始执行 · 免费预演',()=>preview(ticket));
      if(data.live_ready){
      const eventId=add(add(panel,'label','已建档事件编号 '),'input','');
      const businessVersion=add(add(panel,'label','业务版本 '),'input','');
      let pay = btn(panel, "新建真实运行 · 收费", async () => {
        const body={flow_code:current.flow_code,version:current.version,event_id:eventId.value.trim(),business_version:businessVersion.value.trim()};
        if(!body.event_id||!body.business_version){alert('请填写事件编号及业务版本');return;}
        if (!confirm(`提交 ${body.flow_code} V${body.version} · ${body.event_id} / ${body.business_version}，真实模型调用将产生费用，确认提交？`)) return;
        pay.disabled = true;
        try {
          const pendingKey='live-pending:'+JSON.stringify(body);
          const id=sessionStorage.getItem(pendingKey)||crypto.randomUUID();
          sessionStorage.setItem(pendingKey,id);
          let r = await send("/api/event-live/runs", { request_id: id, ...body });
          sessionStorage.removeItem(pendingKey);
          if(ticket===epoch) open(2, 3, r.id);
        } finally {
          pay.disabled = false;
        }
      });
      }else add(panel,'p','正式业务队列：'+(data.live_blockers?.join('；')||'尚未就绪')+(data.local_debug?'。不影响上方真实模型调试。':'。该版本未配置本机调试。'),'sub');
      btn(panel,'查看执行历史',()=>open(2,3));
      add(panel,'p','免费预演仅保留在本页；真实作业可在执行历史回放。','sub');
      const info = add(panel,'div','');
      treeRows(nodes, (n) => {
        info.replaceChildren(); configView(info,n);
        info.scrollIntoView({block:'start'});
      });
      return;
    }
    if (sub === 2) {
      add(panel, "h2", "版本差异 · 相对于左侧版本");
      let choices = list.filter(
        (x) =>
          x.flow_code === selected.split("/")[0] &&
          x.version !== +selected.split("/")[1],
      );
      if (!choices.length)
        add(
          panel,
          "p",
          "当前只有一个版本。这里仅供查看，配置管理端创建新版本后才能对比。",
          "accent",
        );
      for (let r of choices)
        btn(
          tree,
          "对比 V" + r.version,
          async () => {
            let d = await api("/api/flows/" + r.flow_code + "/" + r.version);
            clear();
            add(panel, "h2", `当前版本 → V${r.version}`);
            view(panel, diff(nodes, d.nodes));
          },
          "node",
        );
      return;
    }
    $('note').textContent=`${selected} · ${nodes.length} 个节点 · 只读`;
    const branch=treeRows(nodes,n=>{clear();configView(panel,n)});
    branch.querySelector('button.node')?.click();
  }
  function traceView(body,s,scope,binding){
    const actions=s.动作||[],groups=actionGroups(actions);
    const mount=actions.find(a=>a.kind==='assembly'),res=mount?.资源||{};
    const models=groups.filter(g=>g.kind==='model');
    const tools=groups.filter(g=>g.kind==='tool');
    const checks=actions.filter(a=>a.kind==='validation');
    const byCall=new Map(tools.map(g=>[g.items[0].call_id,g.items]));
    const labels={get_skill_instructions:'读取 Skill 说明',get_skill_reference:'读取参考资料',
      history:'历史候选',market:'行情',graph:'图谱'};
    const status={no_other_archived_event:'没有其他已归档事件',not_in_snapshot:'快照未含该数据'};
    const show=(name,text)=>add(line(body,name),'span',text);
    const pretty=x=>JSON.stringify(x,null,2);
    const code=(p,x)=>{const pre=add(p,'pre',pretty(x));pre.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;user-select:text';};
    const rule=scope?.stages?.[binding?.stage];
    add(body,'h3','输入与装配');
    if(s.input||s.请求输入)code(body,s.input||s.请求输入);
    if(res.agent_ref)show('智能体',res.agent_ref.id+' · V'+res.agent_ref.version);
    show('模型',(mount?.模型||'未记录')+' · '+models.length+' 次请求，含重试 '+models.filter(g=>g.items[0].尝试>1).length+' 次');
    if(mount?.预算)show('重试策略','每轮最多重试 '+mount.预算.max_retries+' 次'+(scope?.model_limit?' · 全流程含重试最多 '+scope.model_limit+' 次请求':''));
    show('规则',[res.rule_version,binding?.module,binding?.stage].filter(Boolean).join(' / ')||'未记录');
    const pins=Object.entries(res.skills||{});
    for(const [key,digest] of pins){
      const read=actions.filter(a=>a.返回?.skill_name===key);
      const refs=read.map(a=>a.返回.reference_path).filter(Boolean);
      show('Skill 已挂载',key+' · '+digest.slice(0,12));
      show('实际读取',[read.some(a=>a.返回.name==='get_skill_instructions')?'SKILL.md':'说明无读取凭据',...refs].join('、'));
    }
    if(res.prompt_ids?.length)show('提示词',res.prompt_ids.map(x=>x.id+' V'+x.version).join('、'));
    if(res.tools)show('业务工具',res.tools.map(x=>labels[x]||x).join('、')||'未指定');
    if(mount)jsonBox(body,'装配与预算 JSON',mount);
    add(body,'h3','模型与工具 · 按请求轮次');
    for(const g of models){
      const request=g.items.find(a=>a.输入),reply=g.items.find(a=>a.状态码||a.工具请求||a.输出!=null);
      const calls=reply?.工具请求||[];
      const box=add(body,'div','','traceRow');
      const names=[...new Set(calls.map(c=>labels[c.function?.name]||c.function?.name))];
      const attempt=g.items[0].尝试||1;
      const failed=g.items.find(a=>a.动作==='模型响应失败');
      if(reply?.格式处理)add(box,'p',reply.格式处理,'accent');
      if(failed?.字段错误)add(box,'p','校验不通过 · '+JSON.stringify(failed.字段错误),'badtext');
      if(failed)add(box,'p',failed.原因+(failed.重试耗尽?' · 重试耗尽':failed.可重试?' · 可重试':' · 不重试'),'badtext');
      add(box,'strong','第 '+g.items[0].序号+' 轮 · '+(attempt>1?'重试 '+(attempt-1)+' · ':'')+(calls.length?names.join('、'):reply?.输出?'返回结果':'未取得结果'));
      add(box,'div',[reply?.状态码?'HTTP '+reply.状态码:'响应未确认',reply?.tokens?reply.tokens+' tokens':'',request?.路径||''].filter(Boolean).join(' · '),'sub');
      for(const call of calls){
        const items=byCall.get(call.id)||[];
        const req=items.find(a=>a.工具),val=items.find(a=>a.动作==='工具返回')?.返回;
        const http=items.filter(a=>a.kind==='http');
        if(!req){add(box,'div',(call.function?.name||'工具')+' · 仅有模型请求，未记录执行','badtext');continue;}
        byCall.delete(call.id);
        if(val?.skill_name){
          add(box,'div','本地读取 · '+val.skill_name+'/'+(val.reference_path?'references/'+val.reference_path:'SKILL.md')+' · 摘要 '+val.digest.slice(0,10));
        }else{
          add(box,'div',req.工具+' · 模型传参 '+JSON.stringify(req.入参));
          for(const x of http){
            add(box,'div',[scope?'本机业务服务':'业务接口',x.method,x.path,'→',x.status??'未响应',x.duration_ms+' ms'].join(' '));
            add(box,'div','HTTP 请求体 '+JSON.stringify(x.body));
          }
          if(val!==undefined)add(box,'div','工具返回 · '+(status[val?.status]||'')+' '+JSON.stringify(val));
          else add(box,'div','没有成功返回凭据','badtext');
        }
      }
      jsonBox(box,'本轮请求、响应与工具证据 JSON',{模型:g.items,工具:tools.filter(t=>calls.some(c=>c.id===t.items[0].call_id)).map(t=>t.items)});
    }
    for(const [,items] of byCall)jsonBox(body,'独立工具记录 · '+(items[0].工具||'未关联轮次'),items);
    for(const a of actions.filter(x=>x.预算拒绝))add(body,'p',a.动作,'badtext');
    if(checks.length)add(body,'p',checks.map(a=>a.动作).join(' · '),'accent');
    if(s.output!==undefined||s.未通过输出){
      add(body,'h3',s.未通过输出?'模型返回 · 校验未通过':'节点输出');
      code(body,s.未通过输出||s.output);
    }
    if(rule?.output_schema)jsonBox(body,'JSON Schema · 输出校验',rule.output_schema);
    if(rule?.fields)jsonBox(body,'输出字段约束 JSON',rule.fields);
    if(actions.length)jsonBox(body,'本节点处理过程 JSON · 已脱敏',actions);
  }
  function functionReads(logs,code,rule){
    const calls=logs.filter(x=>x.node===code);
    if(calls.length)return {linked:true,calls};
    return {linked:false,calls:logs.filter(x=>!x.node&&(rule.operation==='event'
      ? x.path?.startsWith('/demo/events/')
      : rule.queries?.some(q=>x.path==='/demo/event-library/query/'+q)))};
  }
  function functionView(p,d,n,s,rule){
    const {linked,calls}=functionReads(d.HTTP||[],n.node_code,rule);
    add(p,'h3','业务函数直接读取 · 本机模拟 Java 服务');
    add(p,'p',d.配置.rule_version+' · '+n.config.binding.stage+' · 无需模型调用','sub');
    if(!linked)add(p,'p',calls.length?'历史运行仅按接口路径比对，原记录没有节点编号。':'未找到可核对的业务请求。','sub');
    for(const x of calls){
      add(p,'p',x.method+' '+x.path+' · HTTP '+(x.status??'未返回')+' · '+(x.duration_ms??'—')+' ms','traceRow');
      if(x.body)jsonBox(p,'请求参数',x.body,true);
    }
    if(rule.operation==='coverage'){
      add(p,'p','本次只检查数据覆盖情况，HTTP 成功不代表取得了业务数据。','sub');
      for(const [key,r] of Object.entries(s.output||{})){
        const reason=({no_other_archived_event:'没有其他建档事件',not_in_snapshot:'快照中无此数据'})[r?.status];
        add(p,'p',key+' · '+(r?.source??'来源未记录')+' · '+(reason||r?.status||'状态未知'),reason?'badtext':'sub');
      }
    }else if(s.output){
      add(p,'p','按事件 ID 和业务版本读取建档记录，核对租户、事件和版本，再按配置选取字段。','sub');
    }
    if(s.output)jsonBox(p,'函数实际输出 · 非完整 HTTP 响应',s.output,true);
  }
  function constraintText(spec){
    if(spec?.anyOf)return spec.anyOf.map(constraintText).join(' 或 ');
    if(spec?.enum)return '限选 '+spec.enum.join(' / ');
    if(spec?.type){
      const type=({integer:'整数',number:'数字',string:'字符串',boolean:'布尔值',null:'空值',array:'列表'})[spec.type]||spec.type;
      return [type,spec.minimum!=null?'最小 '+spec.minimum:'',spec.maximum!=null?'最大 '+spec.maximum:'',
        spec.minLength!=null?'最短 '+spec.minLength:'',spec.maxLength!=null?'最长 '+spec.maxLength:'',
        spec.pattern?'正则 '+spec.pattern:'',spec.minItems!=null?'最少 '+spec.minItems+' 项':'',
        spec.maxItems!=null?'最多 '+spec.maxItems+' 项':'',spec.items?'元素为 '+constraintText(spec.items):''].filter(Boolean).join(' · ');
    }
    if(spec?.items)return '列表元素限选 '+spec.items.join(' / ');
    if(spec?.min!=null)return '非空文本列表，长度 '+spec.min+'～'+spec.max;
    return ({text:'1～600 字，不能全为空白',string:'字符串，可为空',percent:'0～100 的整数',
      null:'必须为 null',empty:'必须为空列表',bool:'布尔值',nullable_bool:'布尔值或 null'})[spec]||JSON.stringify(spec);
  }
  function resourceView(p,n,scope,step){
    const binding=n.config?.binding;
    if(!binding)return;
    const rule=scope?.module===binding.module?scope.stages?.[binding.stage]:null;
    const actions=step?.动作||[];
    const mounted=actions.find(a=>a.kind==='assembly');
    if(!rule&&!mounted)return;
    const res=mounted?.资源||rule;
    add(p,'h3',mounted?'实际装配与调用':step?'运行时配置 · 未记录装配':'本地业务服务 · 调试配置');
    const show=(label,val)=>add(line(p,label),'span',val);
    show('模块 / 阶段',binding.module+' / '+binding.stage);
    show('规则版本',res.rule_version||scope?.rule_version||'未记录');
    if(res.operation)show('处理方式',res.operation);
    if(res.agent_ref){
      show('智能体',res.agent_ref.id+' · V'+res.agent_ref.version);
      show('模型',mounted?.模型||scope?.model||'未记录');
      const policy=mounted?.预算||rule?.policy;
      if(policy)show('模型请求上限',policy.max_model_calls+' 次');
      show('业务工具',(res.tools||res.required_tools||[]).join('、')||'未指定');
      for(const [name,digest] of Object.entries(res.skills||{})){
        const code=add(line(p,'技能包 · Skill'),'code',name+' · '+digest.slice(0,12));
        code.title=digest;
      }
      if(res.prompt_ids?.length)show('提示词',res.prompt_ids.map(x=>x.id+' V'+x.version).join('、'));
      show('输出字段',(res.output_fields||Object.keys(rule?.fields||{})).join('、')||'未记录');
    }
    if(step&&(mounted||res.agent_ref)){
      const calls=actions.filter(a=>a.kind==='tool'&&a.工具);
      const reads=actions.filter(a=>a.kind==='tool'&&a.返回?.reference_path);
      show('模型请求',actions.filter(a=>a.kind==='model'&&a.动作==='请求模型').length+' 次');
      show('工具请求',calls.map(a=>a.工具).join(' → ')||'无记录');
      if(res.skills&&Object.keys(res.skills).length)show('已读取资料',reads.map(a=>a.返回.reference_path).join('、')||'无读取凭据');
      show('校验记录',actions.filter(a=>['validation','failure'].includes(a.kind)).map(a=>a.动作).join(' · ')||'无记录');
    }
    if(rule?.output_schema)jsonBox(p,'JSON Schema · 输出校验',rule.output_schema);
    if(rule?.fields){
      const box=add(p,'details','');
      add(box,'summary','输出 JSON 字段约束');
      add(box,'pre',JSON.stringify(rule.fields,null,2));
    }
  }
  function bindingView(p,n){
    const binding=n.config?.binding;
    const labels=new Map([['module_rule','模块规则'],['function','业务函数'],['analyst','分析师']]);
    const {inputs,consumers}=nodeLinks(nodes,n);
    add(p,'h3','执行依据 · 编排声明');
    if(binding){
      const source=labels.get(binding.source);
      add(line(p,'绑定来源'),'span',source ? source+' · '+binding.source : binding.source || '未配置');
      add(line(p,'业务模块'),'code',binding.module || '未配置');
      add(line(p,'规则阶段'),'code',binding.stage || '未配置');
    }else{
      add(p,'p',n.node_type==='Step'?'未声明 binding，请核对执行配置。':'编排节点，未声明独立执行绑定。','sub');
    }
    if(n.config?.stop===true)add(p,'p','此节点声明终止执行。');
    if(n.remark)add(line(p,'节点说明'),'span',n.remark);
    add(p,'p','此处展示配置。实际 Agent、模型、工具和规则版本以本次运行记录为准。','sub');
    resourceView(p,n,base?.local_debug);
    add(p,'h3','数据交接 · 按契约字段匹配');
    const jump=(box,row)=>{
      const button=btn(box,nodeLabel(row)+' · '+row.node_code,()=>{
        const target=[...tree.querySelectorAll('button.node')].find(el=>el.title===row.node_code);
        target?.click();
        target?.scrollIntoView({block:'nearest'});
        p.scrollTop=0;
      });
      button.style.cssText='margin:2px 5px 2px 0;font-size:13px;overflow-wrap:anywhere';
    };
    for(const input of inputs){
      const box=line(p,'输入 · '+input.name+(input.optional?'（可选）':''));
      if(!input.sources.length)add(box,'span',input.name==='request'?'受理请求 · 见发起流程接口':'无同名节点输出，需核对入口参数或外部来源','sub');
      for(const row of input.sources)jump(box,row);
    }
    if(!inputs.length)add(line(p,'输入'),'span','未声明输入字段');
    add(line(p,'输出'),'code',n.contract?.output || '未声明输出字段');
    if(n.contract?.output){
      const box=line(p,'引用此输出');
      if(!consumers.length)add(box,'span','当前编排内未发现同名输入','sub');
      for(const row of consumers)jump(box,row);
    }
    add(p,'p','点击节点查看配置。字段匹配仅表示候选关系，实际分支和交接以执行记录为准。','sub');
  }
  function configView(p,n){
    add(p,'h2',nodeLabel(n));
    add(p,'p',`${n.node_code} · ${n.node_type}`,'code');
    bindingView(p,n);
    add(p,'h3','节点顺序 · orchestration_node');
    const parent=nodes.find(x=>x.node_code===n.parent_code);
    const siblings=nodes.filter(x=>x.parent_code===n.parent_code&&x.slot===n.slot).sort((a,b)=>a.position-b.position);
    for(const [key,value] of [['节点标识 · node_code',n.node_code],['父节点 · parent_code',parent?`${nodeLabel(parent)} · ${parent.node_code}`:'NULL · 根层'],['分支 · slot',n.slot],['同组顺序 · position',n.position]])view(line(p,key),value);
    const parallel=parent?.node_type==='Parallel',choice=parent?.node_type==='Router';
    add(p,'p',parallel?'同组并行，序号不是开始或完成顺序。':choice?'路由按选择结果执行，序号只排列候选。':'同一父节点、同一分支内按 position 升序。','sub');
    const group=add(p,'div','','topline');
    for(const x of siblings){const b=btn(group,`${x.position} · ${nodeLabel(x)}`,()=>[...tree.querySelectorAll('button.node')].find(el=>el.title===x.node_code)?.click(),x===n?'primary':'');b.title=x.node_code;}
    if(n.node_name!==nodeLabel(n))add(p,'p','数据库名称 · node_name：'+n.node_name,'sub');
    for(const [field,label] of [['config','执行配置'],['contract','输入与输出']]){
      const head=add(p,'div','','topline');
      add(head,'h3',`${label} · ${field}`);
      const help=btn(head,'规则与示例',()=>fieldGuide(field,n));
      help.style.cssText='font-size:12px;padding:4px 9px';
      help.setAttribute('aria-label',field+' 规则与示例');
      const pre=add(p,'pre',JSON.stringify(n[field],null,2));
      pre.dataset.field=field;
      pre.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;user-select:text;max-height:360px;overflow:auto';
      if(field==='config'&&n.config?.sources)add(p,'p','旧版 sources 短码，不代表已解析到发布资源。','sub');
      if(field==='contract'&&!n.contract?.inputs)add(p,'p','未配置 inputs，新执行链无法装配。','badtext');
    }
    if(n.remark)add(p,'p',n.remark,'sub');
  }
  function fieldGuide(field,n){
    const dlg=add(document.body,'dialog','');
    dlg.style.cssText='width:min(850px,92vw);max-height:84vh;overflow:auto;padding:20px;border:1px solid #bcced3;border-radius:14px;color:inherit;background:white';
    dlg.setAttribute('aria-label',field+' 配置说明');
    const bar=add(dlg,'div','','topline');
    add(bar,'h2',field+' · 规则与示例');
    btn(bar,'关闭',()=>dlg.close()).style.marginLeft='auto';
    dlg.onclose=()=>dlg.remove();
    const tabs=add(dlg,'div','','topline'),body=add(dlg,'div','');
    const text=s=>add(body,'p',s,'sub');
    const json=x=>{const el=add(body,'pre',JSON.stringify(x,null,2));el.style.cssText='max-height:46vh;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;user-select:text';return el};
    let turn=0;
    function rules(){
      add(body,'h3','当前节点 · '+n.node_code+' · 数据库原值');json(n[field]);
      text('只读。查看、切换节点或关闭窗口都不会保存、生成版本或发布。');
      if(field==='config'){
        add(body,'h3','新执行链 · binding 只声明来源');
        text('每个执行节点选一种 source。module 与 stage 是规则定位键，不是 Python 函数名。下列示例只说明格式，实际取值须由服务注册。');
        for(const [desc,binding] of [
          ['module_rule · Java 按模块和阶段选择 agent_ref 或 resources，二选一。模型、Prompt、Skill 和工具不在节点重复指定。',{source:'module_rule',module:'event_library',stage:'event_judge'}],
          ['analyst · 按候选人或分工引用获授权的分析师版本，报到与分析可以使用不同阶段。',{source:'analyst',module:'judgment_task',stage:'report'}],
          ['function · 受信业务操作；按阶段解析，不接受脚本或任意网址。',{source:'function',stage:'read_baseline'}]]){text(desc);json({binding})}
        add(body,'h3','节点类型与子节点槽位');
        text('Step：单步，无子节点。Steps：steps 顺序执行。Parallel：steps 并行执行。两种容器的 config 可为 {}。Condition：绑定判断，steps / else_steps 分支。Router：绑定选择器，choices 只执行所选分支。');
        text('Loop：Agno 原生支持，当前新 Worker 尚未接入。旧原生装配路径使用 end_condition 和正整数 max_iterations；Step 使用 agent_id、executor_ref、team_id、workflow_id 四选一；Condition 用 evaluator，Router 用 selector，description 为可选文本。不要与新 binding 混填。');
        add(body,'h3','哪些字段不能当作已生效规则？');
        text('config.sources 是旧 Prompt 短码，human_review 是已有审核配置。新 Worker 不会仅凭这些字段执行。executor.type、tools、output_schema 在此路径没有独立解析保证；写入 JSON 不等于限制工具或启用校验。工具权限只能收窄，不应由节点授予。');
      }else{
        add(body,'h3','新执行链 · 结果名连接上下游');
        text('inputs 必填，值为数组。无输入用 []；request 是入口保留名。引用上游 output，不填写数据库列名。末尾 ? 表示可缺失；缺少必填值则停止，重复、未知或循环引用不允许。');
        text('output 是单个结果名，Step 必填。首字符为英文字母或下划线，其余可含数字，最长 64 位。仅互斥路由可共用结果名，实际只能收到一个来源。容器不自动合成业务结果。');
        text('sources 可选，写来源节点编码，依 inputs 顺序列出，排除 request；同一结果的互斥来源按编码排序。这不是 config.sources。');
        json({inputs:['request'],output:'event'});json({inputs:['event'],sources:['read'],output:'classification'});json({inputs:['classification','impact_path','trend?'],output:'decision'});
        text('output 只是结果名，不是内容校验。字段类型、必填项、业务裁决、工具证据由冻结规则及受信校验服务校验，不能从名称推断。');
      }
    }
    async function examples(ticket){
      text('从数据库加载当前可见的所有流程与版本，原值不补默认配置。');
      try{
        const list=await api('/api/flows');if(ticket!==turn||!dlg.open)return;
        const select=add(body,'select','');select.setAttribute('aria-label','示例流程与版本');
        for(const r of list){const opt=add(select,'option',`${r.flow_name} · V${r.version} · ${fmt(r.status)}`);opt.value=r.flow_code+'/'+r.version;}
        if(list.some(r=>r.flow_code+'/'+r.version===selected))select.value=selected;
        const info=text(''),out=json([]);let seq=0;
        select.onchange=async()=>{
          const id=++seq;out.textContent='';info.textContent='正在读取…';
          try{
            const d=await api('/api/flows/'+select.value);if(id!==seq||ticket!==turn)return;
            const rows=d.nodes.map(({node_code,node_name,node_type,parent_code,slot,position,config,contract})=>({node_code,node_name,node_type,parent_code,slot,position,config,contract}));
            info.textContent=`数据库原值 · ${rows.length} 个节点 · ${rows.filter(x=>!x.contract?.inputs).length} 个缺少 inputs。历史草稿不代表可执行模板。`;
            out.textContent=JSON.stringify(rows,null,2);
          }catch(e){if(id===seq)info.textContent=e.message}
        };await select.onchange();
      }catch(e){if(ticket===turn)text(e.message)}
    }
    for(const [label,fn] of [['字段规则',rules],['全部流程 · 完整 JSON',examples]]){
      const b=btn(tabs,label,()=>{body.replaceChildren();for(const t of tabs.children)t.className=t===b?'primary':'';return fn(++turn)});
    }
    dlg.showModal();tabs.firstElementChild.click();
  }
  function disabledEditor(){
    const actions = add(tree, "div", "", "topline");
    let root;
    const payload = () => ({ digest: base.digest, latest: base.latest, nodes });
    btn(actions, "校验", async () => {
      let x = await post("validate", payload());
      $("note").textContent = `${x.count} 个节点结构校验通过 · 不代表可执行`;
    });
    btn(actions, "修改对比", () => {
      clear();
      add(panel, "h2", "保存前差异");
      view(panel, diff(base.nodes, nodes));
    });
    btn(
      actions,
      `新建版本 V${base.latest + 1} · 保存草稿`,
      async () => {
        const warning = selected.startsWith("event-library/")
          ? "新版本将成为发起页唯一可选版本。当前收费执行器仅支持 V2，新草稿将暂不可收费执行。"
          : "发起页将只显示新版本。";
        if (
          !confirm(
            `以 ${selected} 当前内容创建 V${base.latest + 1} 草稿？不会覆盖原版，也不会发布。\n${warning}`,
          )
        )
          return;
        let r = await post("drafts", payload());
        dirty = false;
        selected = selected.split("/")[0] + "/" + r.version;
        open(0, 1);
      },
      "primary",
    );
    function draw(n) {
      root?.remove();
      root = treeRows(nodes, edit);
      if (n) edit(n);
    }
    function edit(n) {
      active = n;
      clear();
      add(panel, "h2", n.node_name);
      add(panel, "div", `${n.node_code} · ${n.node_type}`, "code");
      let tools = add(panel, "div", "", "topline");
      btn(tools, "复制为同级节点", () => {
        let k = prompt("新节点唯一编码（字母、数字、下划线）");
        if (!k) return;
        if (
          !/^[a-zA-Z0-9_-]{1,64}$/.test(k) ||
          nodes.some((x) => x.node_code === k)
        )
          throw Error("节点编码非法或重复");
        let copy = structuredClone(n);
        copy.node_code = k;
        copy.node_name += " 副本";
        copy.position =
          1 +
          Math.max(
            ...nodes
              .filter(
                (x) => x.parent_code === n.parent_code && x.slot === n.slot,
              )
              .map((x) => x.position),
          );
        nodes.push(copy);
        changed();
        draw(copy);
      });
      for (let [name, dir] of [
        ["上移", -1],
        ["下移", 1],
      ])
        btn(tools, name, () => {
          let a = nodes
              .filter(
                (x) => x.parent_code === n.parent_code && x.slot === n.slot,
              )
              .sort((x, y) => x.position - y.position),
            b = a[a.indexOf(n) + dir];
          if (b) {
            [n.position, b.position] = [b.position, n.position];
            changed();
            draw(n);
          }
        });
      btn(
        tools,
        "移除节点",
        () => {
          if (
            nodes.some((x) => x.parent_code === n.node_code) ||
            nodes.length === 1
          )
            throw Error("请先移走子节点，并至少保留一个根节点");
          if (confirm("仅从工作副本移除此节点？")) {
            nodes = nodes.filter((x) => x !== n);
            changed();
            draw(nodes[0]);
          }
        },
        "badtext",
      );
      add(panel, "h3", "01 节点属性 · orchestration_node");
      const prop = (title, key, value) => {
        let el = line(panel, title + " · " + key);
        add(el, "span", String(value ?? "未配置"));
      };
      prop("所属流程", "flow_code", selected.split("/")[0]);
      prop("版本", "version", selected.split("/")[1]);
      prop("节点编码", "node_code", n.node_code);
      input(panel, "节点名称 · node_name", n.node_name, (v) => {
        n.node_name = v;
        changed();
        draw();
      });
      input(panel, "说明 · remark", n.remark, (v) => {
        n.remark = v;
        changed();
      });
      const kinds = {
        Step: "单步执行一个动作",
        Steps: "按顺序执行一组子节点",
        Parallel: "并行执行子节点并等待汇合",
        Condition: "按条件选择成立或不成立分支",
        Router: "由选择器决定执行哪些分支",
        Loop: "按终止条件和次数上限循环",
      };
      const typeBox = input(
        panel,
        "Agno 类型 · node_type",
        n.node_type,
        (v) => {
          let matches = base.nodes.filter((x) => x.node_type === v);
          if (!matches.length) return;
          if (
            v === "Step" &&
            nodes.some((x) => x.parent_code === n.node_code)
          ) {
            typeBox.value = n.node_type;
            $("error").textContent = "请先移走子节点";
            return;
          }
          if (
            !confirm("改变类型会替换原执行配置。请重新核对绑定和子节点槽位。")
          ) {
            typeBox.value = n.node_type;
            return;
          }
          n.node_type = v;
          n.config = structuredClone(matches[0].config);
          changed();
          draw(n);
        },
        Object.entries(kinds).map(([k, v]) => [k, k + " · " + v]),
      );
      for (const o of typeBox.options)
        if (!base.nodes.some((x) => x.node_type === o.value)) {
          o.disabled = true;
          o.textContent += "（本版无可用绑定）";
        }
      add(
        panel,
        "p",
        kinds[n.node_type] +
          "。类型控制执行方式，下面的配置才决定具体做什么。灰色类型缺少本版授权模板。",
        "sub",
      );
      add(panel, "h3", "02 在流程中的位置");
      function below(x) {
        while (x) {
          if (x === n) return true;
          x = nodes.find((y) => y.node_code === x.parent_code);
        }
        return false;
      }
      input(
        panel,
        "父节点 · parent_code",
        n.parent_code,
        (v) => {
          n.parent_code = v || null;
          n.position =
            1 +
            Math.max(
              0,
              ...nodes
                .filter((x) => x !== n && x.parent_code === n.parent_code)
                .map((x) => x.position),
            );
          n.slot =
            nodes.find((x) => x.node_code === v)?.node_type === "Router"
              ? "choices"
              : "steps";
          changed();
          draw(n);
        },
        [
          ["", "根节点"],
          ...nodes
            .filter((x) => x.node_type !== "Step" && !below(x))
            .map((x) => [x.node_code, x.node_name]),
        ],
      );
      input(
        panel,
        "所属分支 · slot",
        n.slot,
        (v) => {
          n.slot = v;
          changed();
          draw();
        },
        {
          Condition: [
            ["steps", "条件成立 · steps"],
            ["else_steps", "否则 · else_steps"],
          ],
          Router: [["choices", "候选分支 · choices"]],
        }[nodes.find((x) => x.node_code === n.parent_code)?.node_type] || [
          ["steps", "常规步骤 · steps"],
        ],
      );
      input(panel, "同级顺序 · position", n.position, (v) => {
        n.position = Number(v);
        changed();
        draw();
      }).type = "number";
      add(
        panel,
        "p",
        "顺序只在同一父节点、同一分支内比较。并行分支的序号不决定完成先后。",
        "sub",
      );
      add(panel, "h3", "03 这个节点做什么 · config");
      const cfg = n.config,
        b = cfg.binding || {},
        templates = base.nodes
          .filter((x) => x.node_type === n.node_type)
          .filter(
            (x, i, a) =>
              a.findIndex((y) => pretty(y.config) === pretty(x.config)) === i,
          );
      if (templates.length > 1) {
        input(
          panel,
          "执行配置 · config",
          templates.findIndex((x) => pretty(x.config) === pretty(cfg)),
          (v) => {
            n.config = structuredClone(templates[+v].config);
            changed();
            draw(n);
          },
          templates.map((x, i) => [
            String(i),
            Object.keys(x.config).length
              ? x.node_name +
                " · " +
                (x.config.binding?.stage ||
                  x.config.executor_ref ||
                  x.node_code)
              : "无显式绑定（按节点编码装配）",
          ]),
        );
        add(
          panel,
          "p",
          "只复制本版同类型节点的配置，不复制名字或输入输出。更改后需执行器支持，保存不等于可运行。",
          "sub",
        );
      }
      const explain = {
        module_rule: "由 Java 业务规则提供配置",
        function: "调用已注册的业务函数",
      };
      if (b.source)
        prop(
          "配置来源",
          "config.binding.source",
          (explain[b.source] || b.source) + " · " + b.source,
        );
      if (b.module)
        prop(
          "所属业务模块",
          "config.binding.module",
          {
            event_library: "事件库",
            event: "事件模块",
            judgment_task: "研判任务",
            cross_judgment: "交叉研判",
          }[b.module] +
            " · " +
            b.module,
        );
      if (b.stage)
        prop("规则或函数标识", "config.binding.stage", word(b.stage));
      if (cfg.sources)
        prop(
          "提示词引用",
          "config.sources",
          cfg.sources
            .map(
              (k) =>
                ({
                  "08": "事件理解",
                  "04": "事件分类",
                  "05": "方向判断",
                  "06": "历史匹配",
                  "07": "风险判断",
                  graph: "图谱传导",
                  trend: "走势初判",
                })[k] +
                " (" +
                k +
                ")",
            )
            .join("、"),
        );
      if (!Object.keys(cfg).length)
        add(
          panel,
          "p",
          n.node_type === "Step"
            ? "没有单独配置，按受信执行器和节点编码装配，不需要填写函数名。"
            : kinds[n.node_type] + "；按流程装配，不需要填写提示词。",
          "accent",
        );
      for (const [k, v] of Object.entries(cfg))
        if (!["sources", "binding"].includes(k))
          view(
            line(
              panel,
              {
                executor_ref: "执行函数",
                evaluator: "判断函数",
                selector: "分支选择器",
                max_iterations: "循环上限",
                end_condition: "停止条件",
              }[k] +
                " · config." +
                k,
            ),
            v,
          );
      add(panel, "h3", "04 输入从哪里来，结果交给谁 · contract");
      add(
        panel,
        "p",
        "contract 是节点表的一列。下面填的是流程中传递数据用的名字，不是数据库列名、实际值或 SQL。上游输出的名字就是下游可选的输入。",
        "sub",
      );
      if (selected.startsWith("event-library/"))
        add(
          panel,
          "p",
          "此版事件库由执行器直接传参，原契约为空时无需填写。新增契约会改变结构，当前预演不支持该变化。",
          "accent",
        );
      const upstream = [];
      function earlier(x) {
        const parent = nodes.find((t) => t.node_code === x.parent_code);
        if (parent) earlier(parent);
        if (!parent || ["Steps", "Loop"].includes(parent.node_type))
          for (const a of nodes.filter(
            (t) =>
              t.parent_code === x.parent_code &&
              t.slot === x.slot &&
              t.position < x.position,
          )) {
            upstream.push(a);
            if (["Parallel", "Steps"].includes(a.node_type))
              upstream.push(
                ...nodes.filter((t) => t.parent_code === a.node_code),
              );
          }
      }
      earlier(n);
      for (const [k, title, hint] of [
        ["inputs", "需要的数据", "选择流程入口或上游已经输出的数据名。"],
        [
          "sources",
          "依赖哪个节点",
          "只有需要显式引用节点时才选，填节点编码，不控制执行顺序。",
        ],
      ]) {
        const items = n.contract[k] || [],
          options = new Map(
            k === "inputs" ? [["event", "流程入口 · event"]] : [],
          );
        for (const x of upstream) {
          const key = k === "inputs" ? x.contract.output : x.node_code;
          if (key) options.set(key, x.node_name + " → " + key);
        }
        let box = line(panel, title + " · contract." + k);
        add(box, "p", hint, "sub");
        for (const key of items) {
          let chip = btn(box, (options.get(key) || key) + " ×", () => {
            let left = items.filter((t) => t !== key);
            if (left.length) n.contract[k] = left;
            else delete n.contract[k];
            changed();
            draw(n);
          });
          chip.title = "移除此引用";
        }
        let pick = add(box, "select", "");
        pick.setAttribute("aria-label", "contract." + k);
        let placeholder = add(pick, "option", "选择并添加（可多选）");
        placeholder.value = "";
        for (let [key, label] of options)
          if (!items.includes(key)) add(pick, "option", label).value = key;
        if (pick.options.length === 1) {
          pick.disabled = true;
          placeholder.textContent = "无其他可选项";
        }
        pick.onchange = () => {
          if (pick.value) {
            n.contract[k] = [...items, pick.value];
            changed();
            draw(n);
          }
        };
      }
      input(panel, "输出名称 · contract.output", n.contract.output, (v) => {
        if (v.trim()) n.contract.output = v.trim();
        else delete n.contract.output;
        changed();
      }).placeholder = "如 trend（只填一个标识）";
      const consumers = nodes.filter(
        (x) =>
          x.contract.sources?.includes(n.node_code) ||
          (n.contract.output && x.contract.inputs?.includes(n.contract.output)),
      );
      add(
        panel,
        "p",
        "示例：走势初判读取 classification（判别结果）和 impact_path（图谱路径），输出 trend（走势），供放行节点读取。",
        "sub",
      );
      add(
        panel,
        "p",
        "当前契约中引用本节点或其输出：" +
          (consumers.map((x) => x.node_name).join("、") ||
            "未声明，不代表没有后续步骤。"),
        "accent",
      );
      raw(n);
    }
    draw(nodes.find((n) => !n.parent_code));
  }
  async function methods(ticket) {
    let ms = await api("/api/business/methods");
    if (ticket !== epoch) return;
    let filter = add(tree, "input", "");
    filter.placeholder = "搜索接口名称或函数";
    let list = add(tree, "div", "");
    function draw() {
      list.replaceChildren();
      for (let m of ms.filter(
        (m) =>
          (section === 0 || sub === 2
            ? m.name === "batch_rules"
            : sub === 3
              ? m.enabled && m.name !== "batch_rules"
              : true) && (m.label + m.name).includes(filter.value),
      )) {
        let b = btn(
          list,
          m.label,
          () => {
            clear();
            add(panel, "h2", m.label);
            add(panel, "p", m.name + m.signature, "code");
            if (!m.enabled) {
              add(panel, "p", "只展示签名，未授权单独调用。", "accent");
              return;
            }
            let args = structuredClone(m.example);
            function form(obj) {
              for (let [k, x] of Object.entries(obj)) {
                if (Array.isArray(x) && x.every((i) => typeof i === "string"))
                  input(
                    panel,
                    word(k),
                    x.join(", "),
                    (v) => (obj[k] = v.split(/[,，]/).map((a) => a.trim())),
                  );
                else if (x && typeof x === "object") form(x);
                else input(panel, word(k), x, (v) => (obj[k] = v));
              }
            }
            form(args);
            let out = add(panel, "div", "", "topline");
            btn(
              out,
              "发送只读请求",
              async () => {
                let d = await send("/api/business/methods/" + m.name, args);
                resp.replaceChildren();
                for (let c of d.calls)
                  add(
                    resp,
                    "p",
                    `${c.status} · ${c.method} ${c.path} · ${c.duration_ms} ms`,
                    "accent",
                  );
                add(resp,'h3','接口响应 · JSON');
                add(resp,'pre',JSON.stringify(d.result,null,2));
              },
              "primary",
            );
            btn(out, "恢复示例", () => b.click());
            let resp = add(panel, "div", "");
          },
          "node",
        );
        add(b, "small", m.enabled ? "可试调" : "仅查看");
      }
    }
    filter.oninput = draw;
    draw();
    list.querySelector("button")?.click();
  }
  const path = "/api/event-live/runs";
  const archivePath='/api/event-live/archive';
  const running=s=>['queued','pending','running','processing','claimed'].includes(s);
  let lastPreview, historyList=[];
  const cursor=()=>({node:null,tab:2});
  async function preview(ticket){
    const now=Math.floor(Date.now()/1000), focus=cursor();
    const state={id:'免费预演',预演:true,编排:nodes,步骤:[],业务状态:'读取业务规则',status:'running',created_at:now,started_at:now};
    renderRun(state,focus);
    const res=await fetch('/api/flows/'+selected+'/stream',{method:'POST',headers:{'X-Pilot':'v3','X-Editor':document.documentElement.dataset.console,'Content-Type':'application/json'},body:JSON.stringify({latest:base.latest,digest:base.digest})});
    if(!res.ok)throw Error((await res.json()).detail||'预演失败');
    const reader=res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buf='';
    while(true){
      const {value,done}=await reader.read();
      if(done)throw Error('预演连接中断，请重新发起');
      buf+=value;
      const lines=buf.split('\n');buf=lines.pop();
      for(const text of lines){
        if(!text)continue;
        const {step,result,error}=JSON.parse(text);
        if(error)throw Error(error);
        if(step){
          state.步骤=state.步骤.filter(x=>x.编号!==step.编号).concat(step);
          state.业务状态='免费预演 · 执行中';
          if(ticket===epoch){renderRun(state,focus);await new Promise(r=>requestAnimationFrame(()=>r()));}
        }
        if(result){
          lastPreview={...state,...result,规则:result.规则快照,步骤:result.步骤.map(s=>({编号:s.编号,status:s.状态,...s.记录})),completed_at:Math.floor(Date.now()/1000)};
          if(ticket===epoch)renderRun(lastPreview,focus);
          return;
        }
      }
    }
  }
  function renderRun(d,focus){
    const oldScroll=tree.scrollTop,oldTop=panel.scrollTop;
    const expanded=[...panel.querySelectorAll('details')].map(e=>e.open);
    tree.replaceChildren();clear();
    const list=d.编排, byCode=k=>list.find(x=>x.node_code===k), title=k=>byCode(k)?nodeLabel(byCode(k)):({request:'冻结请求'}[k]||k);
    const records={};
    for(const row of [...d.步骤,...(d.控制节点||[])]){
      const code=row.节点||(row.编号==='event_judge'?'classify':row.编号==='route'?row.input:row.编号);
      if(code)records[code]=row;
    }
    const busy=running(d.status);
    for(const [stage,group] of Object.entries(d.调用?.模型||{})){
      const k=stage==='event_judge'?'classify':stage;
      const pending=Object.entries(group).filter(([,v])=>v.at(-1)?.status==='pending').map(([a])=>word(a));
      if(pending.length&&!busy&&records[k]){
        records[k]={...records[k],status:'调用未确认',说明:'已预占，未取得确定结果：'+pending.join('、')+'。未自动重发。'};
        d.业务状态='调用未确认 · '+pending.join('、');
      }
    }
    const states={};
    for(const n of list){
      const k=n.node_code;
      states[k]=nodeState(n,records,d.scope_codes,busy);
    }
    const current=Object.keys(records).find(k=>records[k].status==='running');
    if(!d.预演&&!d.deployment_id&&records.classify&&!records.classify.上游&&records.read?.output){
      for(const [k,s] of Object.entries(records)){
        if(!s.input||typeof s.input!=='object')continue;
        const matches=[];
        for(const [field,source,key] of [['事件','read','extraction'],['品种','read','variety'],['判别','classify'],['图谱','graph_path'],['置信度','classify','confidence'],['风险','classify','risk_level'],['类型','classify','content_type']]){
          const out=records[source]?.output,value=key?out?.[key]:out;
          if(value!=null&&JSON.stringify(value)===JSON.stringify(s.input[field]))matches.push({字段:field,相符节点:title(source),内容:value});
        }
        if(matches.length)s.历史比对=matches;
      }
    }
    const target=focus.node||current||Object.keys(records).find(k=>['failed','调用未确认'].includes(records[k].status))||(records.classify?'classify':list[0]?.node_code);
    $('note').textContent=(d.local_debug?'本地覆盖检查 · 未经业务裁决 ｜ ':'')+`${d.预演?'免费预演':d.id} · ${fmt(d.status)} · ${d.业务状态} ｜ ${times(d).join(' ｜ ')}`;
    const bar=add(tree,'div','','topline');
    btn(bar,'发起执行',()=>open(2));btn(bar,'执行历史',()=>open(2,3));
    if(historyList.length && sub===3){
      const key=add(tree,'input','');key.placeholder='输入运行号或请求 UUID，回车查询';key.onkeydown=e=>{if(e.key==='Enter')open(2,3,key.value.trim())};
      const sel=add(tree,'select','');sel.setAttribute('aria-label','切换历史作业');
      for(const row of historyList){const o=add(sel,'option',`${stamp(row.created_at)} · ${row.来源||'事件库并行'} · ${row.id.slice(-6)}`);o.value=row.id;}
      sel.value=d.id;sel.onchange=()=>open(2,3,sel.value);
    }
    add(tree,'p',`${d.业务状态} · ${d.步骤.filter(s=>s.status==='completed').length} 个业务步骤完成`,'accent');
    const root=treeRows(list,n=>{focus.node=n.node_code;show(n);},states);
    function show(n){
      clear();const k=n.node_code,s=records[k]||{},stage=n.config?.binding?.stage||(k==='classify'?'event_judge':k);
      root.reveal(k);
      add(panel,'h2',nodeLabel(n)+' · '+fmt(states[k]));
      add(panel,'p',`${s.编号||k} · ${n.node_type}${s.duration_ms!=null?' · '+s.duration_ms+' ms':''}`,'code');
      const tested=n.node_type==='Condition'&&typeof s.output==='boolean';
      const routing=n.node_type==='Router'&&typeof s.output==='string'&&byCode(s.output)?.parent_code===k;
      const decision=tested?`条件结果：${s.output?'满足':'不满足'}`:routing?`选中 → ${title(s.output)}`:'';
      const frozen=d.配置?.stages?.[stage];
      if(s.status==='failed'){
        const failure=s.动作?.find(a=>a.kind==='failure');
        const issue=s.异常字段?.length?s.异常字段.join('、')+' 必须是非空文本，实际为空或缺失':failure?.类型||failure?.动作||'请检查调用与校验记录';
        add(panel,'p','执行失败 · '+issue+'。没有已确认的下游输出。','diagnostic');
      }
      if(decision){
        add(panel,'p',decision,'accent');
        const path=frozen?.path;
        if(path?.length){
          const value=path.reduce((obj,field)=>obj?.[field],s.input);
          add(panel,'p','分流依据 · '+path.join('.')+' = '+JSON.stringify(value)+' ｜ '+d.配置.rule_version,'traceRow');
        }
        for(const input of Object.values(s.input||{})){
          if(input&&typeof input==='object'&&'risk_level' in input){
            if(input.confidence!=null)add(panel,'p','相关性置信度 '+input.confidence+' / 100 · 与风险等级分别记录','sub');
            add(panel,'p','风险等级 · '+(input.risk_level??'未定级')+'　'+(input.risk_evidence||''),'sub');
          }
        }
      }
      function rulesView(el){
        const review=s.结构复核;
        if(review){
          const name=review.schema||stage;
          const definition=d.配置.stages[name];
          const schema=definition.output_schema;
          const fields=schema?.properties||definition.fields;
          const values=review.schema?s.input[review.field]:(s.未通过输出??s.output);
          add(el,'h3','按冻结规则复核 · '+d.配置.rule_version+' / '+name+(schema?'.output_schema · JSON Schema 2020-12':'.fields'));
          add(el,'p',(review.schema?'检查输入 '+review.field:'检查模型返回')+' · 严格检查类型，禁止额外字段。以下为回放复核，不判断业务结论是否正确。','sub');
          for(const key of new Set([...Object.keys(fields),...Object.keys(review.errors)])){
            const error=review.errors[key];
            const item=add(el,'div','','traceRow');
            add(item,'strong',key+(schema&&!schema.required?.includes(key)?' · 可选':'')+' · '+(error?'未通过 · '+error:'通过'),error?'badtext':'accent');
            add(item,'p',Object.hasOwn(fields,key)?constraintText(fields[key]):'未声明字段','sub');
            add(item,'div','实际值 '+(JSON.stringify(values[key])??'缺失'));
          }
          add(el,'h3','执行时记录');
        }
        if(s.检查?.length)view(el,s.检查);
        else if(frozen?.operation==='event')add(el,'p','函数核对租户、事件 ID 和版本。未单独保存逐项回执。','sub');
        else if(frozen?.operation==='coverage')add(el,'p','函数核对事件身份、摘要、查询类型和覆盖状态。未校验行情数值。','sub');
        else if(frozen?.path)add(el,'p','按配置读取 '+frozen.path.join('.')+'，实际结果为 '+JSON.stringify(s.output),'sub');
        else add(el,'p','未采集逐项校验明细。','sub');
      }
      function destinationView(el){
        add(el,'h3',decision);
        const targets=list.filter(x=>x.parent_code===k&&(!routing||x.node_code===s.output)
          &&['running','completed','failed'].includes(records[x.node_code]?.status));
        if(!targets.length)add(el,'p','暂无分支执行记录。','sub');
        for(const x of targets){
          const dest=x.node_code;
          btn(el,`${title(dest)} · ${fmt(states[dest])}`,()=>{focus.node=dest;focus.tab=0;show(x)});
        }
        add(el,'p','分支执行记录不代表数据接收回执。','sub');
      }
      const row=add(panel,'div','','tabs runTabs');
      const body=add(panel,'div','');
      const rules=d.规则?.stages?.[stage]||d.规则?.[stage];
      const missing=states[k]==='范围外'?'本次调试未包含此节点':busy?'等待执行记录':states[k]==='未命中'?'本次未选择这条分支':!records[k]&&d.status==='failed'?'流程已中断，此节点没有执行记录':'该次运行未采集此项';
      function draw(i){
        focus.tab=i;body.replaceChildren();
        [...row.children].forEach((b,j)=>{b.className=j===i?'primary':'';b.setAttribute('aria-pressed',String(j===i))});
        const tools=add(body,'div','','topline');
        const toggle=on=>body.querySelectorAll('details').forEach(el=>el.open=on);
        btn(tools,'全部展开',()=>toggle(true));btn(tools,'全部收起',()=>toggle(false));
        if(i===5&&decision)destinationView(body);
        if(i===0||i===5){
          const links=i?s.下游:s.上游;
          if(!i&&!links?.length&&s.输入比对?.length){
            add(body,'p','以下字段来自模型请求，与上游输出逐项一致。原运行未保存接收回执。','sub');
            for(const x of s.输入比对)jsonBox(body,title(x.来源节点)+' → '+x.结果名,x.内容,true);
            return;
          }
          if(i&&!links?.length&&s.status==='failed'){
            add(body,'p','当前节点失败，未交付有效结果。','badtext');tools.remove();return;
          }
          if(!links?.length){
            const compare=i?Object.entries(records).flatMap(([dest,r])=>(r.历史比对||[]).filter(a=>a.相符节点===title(k)).map(a=>({字段:a.字段,相符节点:title(dest),内容:a.内容}))):s.历史比对;
            if(compare?.length){add(body,'p','历史输入和输出内容一致，仅供比对，未采集交接回执。','sub');for(const x of compare){const det=add(body,'details','');add(det,'summary',`${x.相符节点} · ${x.字段}`);view(det,x.内容);}}
            else add(body,'p',links?'暂无下游接收记录':missing,'sub');
          }
          for(const link of links||[]){
            const code=link.来源节点||link.接收节点;
            const t=add(body,'details','');t.open=true;
            add(t,'summary',`${i?'交给':'来自'} ${title(code)} · ${link.结果名}${link.已接收===false?' · 未收到':''}`);
            if(link.已接收!==false)view(t,link.内容);
            if(byCode(code))btn(t,'查看对应节点',()=>{focus.node=code;show(byCode(code))});
          }
          if(!i&&s.取参依据)add(body,'p',s.取参依据,'sub');
        }else if(i===1){
          for(const a of s.上游||[])add(body,'p',`${title(a.来源节点)} → ${a.结果名} · ${a.已接收?'已读取':'缺失'}`,'accent');
          for(const a of s.历史比对||[])add(body,'p',`${a.字段} · 与${a.相符节点}输出相符（历史比对）`,'sub');
          if(s.请求输入&&!s.input)add(body,'p','来自已保存的模型请求。未采集独立的节点接收回执。','sub');
          const payload=s.input??s.请求输入;
          if(payload!==undefined)jsonBox(body,'输入 JSON',payload,true);else add(body,'p',missing,'sub');
          if(rules)view(body,{冻结规则:rules});
        }else if(i===2){
          if(s.动作?.some(a=>a.kind==='model')){
            traceView(body,s,d.配置,n.config?.binding);
            return;
          }
          if(d.local_debug&&['event','coverage'].includes(frozen?.operation)){
            functionView(body,d,n,s,frozen);
            return;
          }
          resourceView(body,n,d.配置,s);
          if(decision){
            if(frozen)jsonBox(body,'分流规则 JSON',frozen);
            jsonBox(body,'判断输入 JSON',s.input??missing,true);
            if(s.动作?.length)view(body,s.动作);
            if(s.检查?.length)rulesView(body);
            destinationView(body);
            if(!body.querySelector('details'))tools.remove();
            return;
          }
          if(s.说明&&!s.说明.startsWith('08 '))add(body,'p',s.说明,'sub');
          for(const unit of s.执行单元||[]){
            const details=add(body,'details','');
            add(details,'summary',`分析单元 ${unit.unit_key} · ${unit.agent_ref.id} / V${unit.agent_ref.version} · ${word(unit.记录?.status||'pending')}`);
            view(details,unit.记录??'尚无单元执行记录');
          }
          if(s.receipt?.verified===true&&s.status==='completed'){
            add(body,'p','业务回执与独立回读已核验','accent');view(body,s.receipt);
          }
          const actions=[...(s.动作||[])];
          if(k==='classify'&&actions.length&&!actions.some(a=>a.kind)){
            const count=re=>actions.filter(a=>re.test(a.动作)).length;
            const attempts=count(/^(请求模型|重试模型)$/),retries=count(/^重试模型$/),queries=count(/^请求工具/);
            add(body,'h3',`${actions.length} 项记录 · ${d.预演?'模拟模型请求':'模型请求'} ${d.预演?count(/^模拟模型请求|^模拟重试/):attempts} 次（含重试 ${d.预演?count(/^模拟重试/):retries} 次） · 工具请求 ${queries} 次`);
            add(body,'p','程序控制调用顺序、取数、校验和重试。模型负责理解、分类、方向、相似度评分与风险判断。','sub');
            for(const a of actions.filter(x=>x.原因))add(body,'p',`${word(a.环节||'处理')} · ${typeof a.原因==='string'?a.原因:'返回字段未通过校验'}`,'badtext');
          }
          if(!actions.length||s.status==='running'){
            const groups=[['模型',d.调用?.模型?.[stage]],['工具',d.调用?.工具?.[stage]]];
            if(!actions.length&&groups.some(x=>x[1]))add(body,'p','旧记录按调用类型分组，未记录先后顺序。','sub');
            for(const [type,g] of groups)for(const [a,items] of Object.entries(g||{}))for(const item of items)actions.push({动作:type+' · 第 '+item.attempt+' 次 · '+fmt(item.status),环节:a,返回:item.value});
          }
          if(!actions.length&&s.output!==undefined){
            if(s.input!==undefined)jsonBox(body,'输入 JSON',s.input,true);
            jsonBox(body,'输出 JSON',s.output,true);
          }else if(!actions.length)add(body,'p',n.node_type==='Parallel'?'并行分支的状态见左侧子节点。':missing,'sub');
          actions.forEach(({动作,环节,...rest},j)=>{
            const model=rest.kind?rest.kind==='model':/^(请求模型|重试模型|模型 · )/.test(动作),tool=rest.kind?['tool','http'].includes(rest.kind):/^(请求工具|工具返回|工具 · )/.test(动作);
            const role=({assembly:'基座装配',model:'模型调用',tool:'工具调用',http:'业务 HTTP',validation:'输出校验',failure:'执行异常'})[rest.kind]||(model?'模型调用':tool?'业务接口':动作.startsWith('模拟')?'免费预演':'程序处理');
            const det=add(body,'details',''),summary=add(det,'summary','');
            const badge=add(summary,'span',role);badge.style.cssText=`display:inline-block;font-size:12px;padding:2px 6px;margin-right:8px;border-radius:4px;background:${model?'#e8edff':tool?'#fff1d8':'#e2f4ee'};color:${model?'#364597':tool?'#875107':'#106254'}`;
            add(summary,'span',`${s.动作?.length?j+1+'. ':''}${动作}${环节?' · '+word(环节):''}`,rest.原因?'badtext':'');
            if(rest.原因&&typeof rest.原因==='string')add(summary,'span',' · '+rest.原因,'badtext');
            view(det,rest);
          });
          if(s.预算||rules)view(body,{执行策略:s.预算||rules});
        }else if(i===3){
          if(s.未通过输出){
            jsonBox(body,'模型原始返回 · 未通过校验，不作为下游输入',s.未通过输出,true);return;
          }
          if(s.结果名)add(body,'p',s.结果名,'accent');
          if(s.output && typeof s.output==='object'){
            const empty=Object.entries(s.output).filter(([,v])=>v===null||v===''||(Array.isArray(v)&&!v.length));
            if(empty.length)add(body,'p','空值或空列表 · '+empty.map(([key])=>key).join('、')+'。请结合证据核对。','badtext');
            const json=add(body,'details','');
            add(json,'summary','查看输出 JSON');
            const pre=add(json,'pre',JSON.stringify(s.output,null,2));
            pre.style.cssText='white-space:pre-wrap;overflow-wrap:anywhere;user-select:text';
          }
          view(body,s.output??missing);
          if(decision)destinationView(body);
        }
        else if(tested||d.local_debug){rulesView(body);if(decision)add(body,'p',decision,'accent');}
        else {if(s.校验||!s.检查?.length)add(body,'p',s.校验||missing,s.status==='failed'?'badtext':'accent');for(const c of s.检查||[])view(body,c);for(const a of s.动作||[])if(a.原因)view(body,a);}
        if(!body.querySelector('details'))tools.remove();
      }
      ['上游交接','实际输入','处理过程','实际输出','校验明细','下游交接'].forEach((t,i)=>btn(row,t,()=>draw(i)));
      draw(focus.tab);
    }
    if(byCode(target))show(byCode(target));else add(panel,'p','无步骤记录');
    if(focus.node){tree.scrollTop=oldScroll;panel.querySelectorAll('details').forEach((el,i)=>el.open=expanded[i]??el.open);panel.scrollTop=oldTop;}
    if(sub===3){add(tree,'h3','执行历史 · '+historyList.length);for(const item of historyList){const b=btn(tree,`${stamp(item.created_at)} · ${item.来源||'事件库并行'} · ${fmt(item.status)}`,()=>open(2,3,item.id),'historyRow');b.setAttribute('aria-current',String(d.id===item.id));}}
  }
  function oldRenderRun(d) {
    tree.replaceChildren();
    clear();
    $("note").textContent =
      d.id +
      " · " +
      d.业务状态 +
      " ｜ " +
      times(d)
        .filter((_, i) => !d.预演 || i !== 1)
        .join(" ｜ ") +
      (d.预演 ? "（浏览器计时）" : "（北京时间）");
    btn(tree, "返回执行历史", () => open(2, 3));
    let records = Object.fromEntries(
      d.步骤.map((s, i) => [
        ["read", "classify", "graph_path", "initial_judge", "release", "route"][
          i
        ],
        s,
      ]),
    );
    let route = records.route?.input;
    if (route) records[route] = records.route;
    function evidence(n) {
      clear();
      let k = n.node_code,
        s = records[k];
      add(panel, "h2", n.node_name);
      add(panel, "p", k + " · " + fmt(s?.status || "无独立执行记录"), "code");
      if (!s) {
        add(
          panel,
          "p",
          "此处为编排结构或未命中的分支，不从相邻节点推断执行状态。",
          "accent",
        );
        view(panel, n.config);
        return;
      }
      let stage = k === "classify" ? "event_judge" : k;
      let calls = d.调用?.模型?.[stage],
        tools = d.调用?.工具?.[stage];
      let rules = d.规则?.stages?.[stage] || d.规则?.[stage];
      for (let [title, v] of [
        ["01 上游交接", s.上游],
        ["02 实际输入", s.input],
        [
          "03 处理过程",
          s.说明 || "耗时：" + (s.duration_ms ?? "未采集") + " ms",
        ],
        ["04 实际输出", s.output],
        ["05 校验明细", s.校验],
        ["06 下游交接", s.下游],
      ]) {
        add(panel, "h3", title);
        view(panel, v);
        if (title.startsWith("03")) {
          const order = [
            "judge",
            "history_candidates",
            "match",
            "market_history",
            "risk",
            "graph_candidates",
            "graph",
            "trend",
          ];
          const actions = { ...calls, ...tools };
          for (let a of Object.keys(actions).sort(
            (a, b) => order.indexOf(a) - order.indexOf(b),
          ))
            for (let x of actions[a]) {
              let det = add(panel, "details", "");
              add(
                det,
                "summary",
                word(a) + " · 第 " + x.attempt + " 次 · " + fmt(x.status),
              );
              view(det, x.value);
            }
          if (rules) view(panel, { 执行策略: rules });
        }
        if (title.startsWith("05")) {
          if (s.检查) view(panel, s.检查);
          else add(panel, "p", "历史仅记录整体结果，逐项校验未采集。", "sub");
        }
        if (title.startsWith("06"))
          add(
            panel,
            "p",
            "节点关联按流程推导；无字段交接回执时不代表已送达。",
            "sub",
          );
      }
      raw(s);
    }
    let states = Object.fromEntries(
      Object.entries(records).map(([k, v]) => [k, v.status]),
    );
    treeRows(d.编排, evidence, states);
    add(panel, "h2", d.业务状态);
    add(
      panel,
      "p",
      `技术状态：${fmt(d.status)} · 模型预占 ${d.模型次数 ?? 0} 次 · 未正式写入`,
      "accent",
    );
    view(panel, records.classify?.output || {});
    for (let s of d.步骤.filter((x) => x.status === "failed"))
      add(panel, "p", s.name + " · " + s.校验, "badtext");
    view(panel, { 业务接口: d.HTTP, 规则: d.规则 });
    raw(d);
  }
  async function history(ticket, id) {
    let rows = await api(path + (sub === 2 ? "?queue_only=true" : ""));
    if(ticket!==epoch)return;
    if(sub===3){
      const archive=await api(archivePath);
      if(ticket!==epoch)return;
      const debugRows=document.documentElement.dataset.localDebug?await api('/api/local-debug/runs'):[];
      if(ticket!==epoch)return;
      historyList=[...debugRows,...rows,...archive].sort((a,b)=>b.created_at-a.created_at);
      if(lastPreview)historyList.unshift({...lastPreview,来源:'本页免费预演'});
      if(!id)id=historyList[0]?.id;
      if(id){
        const focus=cursor(), selectedRun=historyList.find(x=>x.id===id||x.id.split('-').at(-1)===id.replaceAll('-',''));
        const [,run,node]=location.hash.split('/');
        if(run===id&&['relevance','classify','initial_judge','release_route'].includes(node))focus.node=node;
        const refresh=async()=>{
          if(ticket!==epoch)return;
          const d=selectedRun?.预演?lastPreview:await api((selectedRun?.local_debug||/^debug-[a-f0-9]{32}$/.test(id)?'/api/local-debug/runs':selectedRun?.deployment_id?archivePath:path)+'/'+encodeURIComponent(selectedRun?.id||id));
          if(ticket!==epoch)return;
          if(selectedRun)selectedRun.status=d.status;
          renderRun(d,focus);
          if(running(d.status))setTimeout(()=>guard(refresh),900);
        };
        return refresh();
      }
    }
    $("note").textContent =
      `北京时间 · 最近 30 条 · 刷新于 ${stamp(Date.now() / 1000)}`;
    if (ticket !== epoch) return;
    if (sub === 2)
      rows = rows.filter((r) =>
        ["running", "queued", "pending", "claimed", "processing"].includes(
          r.status,
        ),
      );
    if (sub === 4) rows = rows.filter((r) => r.status === "paused");
    let key = add(tree, "input", "");
    key.placeholder = "运行号或请求 UUID";
    btn(tree, "查询 / 刷新", () =>
      open(2, key.value.trim() ? 3 : sub, key.value.trim()),
    );
    for (let r of rows) {
      const item = btn(tree, "", () => open(2, 3, r.id), "node");
      item.style.cssText =
        "display:block;padding:12px;border-bottom:1px solid #e2e9ed";
      add(item, "strong", fmt(r.status) + " · " + r.id.slice(-12));
      for (const text of times(r)) add(item, "div", text, "sub");
    }
    if (sub === 4)
      add(
        panel,
        "p",
        "本部署未接入正式人工审核，模拟待确认不产生审核任务。",
        "accent",
      );
    if (!rows.length && !id)
      add(panel, "p", "最近 30 条作业中没有符合条件的记录。");
    if (rows.length)
      add(panel, "p", "选择左侧作业查看冻结流程树和执行证据。", "accent");
  }
  async function monitor(ticket) {
    for (let day of [1, 7, 30])
      btn(
        tree,
        "最近 " + day + " 天",
        () => {
          period = day;
          open(3, sub);
        },
        day === period ? "node good" : "node",
      );
    let d = await api("/api/event-live/metrics?days=" + period);
    if (ticket !== epoch) return;
    let rows = d.rows;
    add(panel, "h2", `事件库 · 近 ${period} 天`);
    add(
      panel,
      "p",
      "仅本机并行部署 · " +
        (d.truncated ? "截取最新 100 条" : "共 " + rows.length + " 条") +
        " · 预占不是计费凭据",
      "sub",
    );
    let stats = add(panel, "div", "", "topline");
    for (let [k, v] of Object.entries({
      技术完成: rows.filter((r) => r.status === "completed").length,
      业务通过: rows.filter(
        (r) => r.status === "completed" && r.去向 && !r.检查失败.length,
      ).length,
      步骤失败: rows.filter((r) => r.检查失败.length).length,
      模型预占: rows.reduce(
        (s, r) => s + r.模型.reduce((a, b) => a + b.次数, 0),
        0,
      ),
    }))
      add(add(stats, "div", k, "kpi"), "b", v);
    for (let r of rows) {
      if (
        sub === 4 &&
        !r.检查失败.length &&
        !r.模型.some((m) => m.次数 > 1 || m.状态 !== "ok") &&
        r.status !== "failed"
      )
        continue;
      btn(
        panel,
        `${r.id} · ${fmt(r.status)} →`,
        () => open(2, 3, r.id),
        "node",
      );
      if (!r.有记录) {
        add(panel, "p", "未采集");
        continue;
      }
      if (sub === 1) view(panel, { 去向: r.去向, 检查失败: r.检查失败 });
      if (sub === 2 || sub === 4)
        for (let m of r.模型)
          add(
            panel,
            "p",
            `${word(m.阶段)} / ${word(m.动作)} · ${fmt(m.状态)} · 重试 ${m.次数 - 1} 次`,
          );
      if (sub === 3) {
        for (let t of r.工具) add(panel, "p", t.动作 + " · " + fmt(t.状态));
        for (let h of r.接口)
          add(
            panel,
            "p",
            `${h.method} ${h.path} · ${h.status} · ${h.duration_ms} ms`,
          );
      }
      if (sub === 4) view(panel, r.检查失败);
    }
  }
  function open(i, j = 1, id) {
    if (!leave()) return;
    dirty = false;
    section = i;
    sub = j;
    let ticket = ++epoch;
    tree.replaceChildren();
    clear();
    tabs.replaceChildren();
    $("title").textContent = groups[i][0];
    $("note").textContent = [
      "选择流程版本，点击节点查看配置",
      "业务 HTTP 接口 · 当前连接模拟 Java · 只读试调",
      "按流程版本区分真实模型调试与免费预演",
      "基于原生作业与会话记录",
    ][i];
    for (let [a, b] of [...nav.children].entries())
      b.setAttribute("aria-current", String(i === a));
    groups[i]
      .slice(1)
      .forEach((s, k) =>
        btn(tabs, s, () => open(i, k + 1), j === k + 1 ? "primary" : ""),
      );
    guard(async () => {
      if (!i && j === 3) {
        let d = await api("/api/flows/functions");
        if (ticket === epoch) showCatalog(d);
      } else if (i === 1 || (!i && j === 4)) await methods(ticket);
      else if (!i || (i === 2 && j === 1)) await flows(ticket);
      else if (i === 2) await history(ticket, id);
      else await monitor(ticket);
    });
  }
  groups.forEach((g, i) =>
    btn(nav, "0" + (i + 1) + "　" + g[0], () => open(i)),
  );
  const routeHash=()=>{const m=location.hash.match(/^#live\/((?:event|debug)-[a-f0-9]{32})(?:\/(relevance|classify|initial_judge|release_route))?$/);if(!m)return false;open(2,3,m[1]);return true;};
  window.addEventListener('hashchange',()=>{if(!routeHash()&&location.hash==='#live')open(2,3)});
  if(routeHash())return;
  if (location.hash === "#live") open(2, 3);
  else if (location.hash === "#events") open(2, 1);
  else if (location.hash === "#business") open(1);
  else open(0);
})();
