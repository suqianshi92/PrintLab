import React, {useEffect, useRef, useState} from 'react';
import {ArrowLeft, Check, ChevronDown, Eye, Focus, History, Plus, RotateCcw, Undo2, X} from 'lucide-react';
import ColorModel from './ColorModel';
import {requestJson} from './request-json';
import './color-studio.css';

const labels = {
  body:'壳体', logo:'标志', slider:'滑盖', lid:'上盖', base:'底座', handle:'手柄',
  shell:'外壳', 'model.stl':'整体', 'source.stl':'整体'
};
const names = {
  'Dark Green':'深绿','Black Walnut':'黑胡桃','White Oak':'白橡木','Ivory White':'象牙白',
  'Latte Brown':'拿铁棕','Charcoal':'炭黑','Jade White':'玉白','Bambu Green':'竹绿',
  'Gold':'金色','Bright Green':'亮绿','Black':'黑色'
};
const partName = p => labels[p.name.toLowerCase()] || (p.name.match(/^v\d+_[a-z]+_(body|logo|slider)$/)?.[1] ?
  labels[p.name.split('_').at(-1)] : p.name);
const colorName = c => c ? names[c.name] || c.name : '原色';
const same = (a,b) => Object.keys(a).length === Object.keys(b).length && Object.entries(a).every(([k,c]) => b[k]?.id === c.id);
const verbs = {snapshot:'保存了方案', confirm:'确认了配色', paint:'调整了颜色', apply:'应用了方案', propose:'添加了方案',
  define:'定义了分件', undo:'撤销了改动', reset:'恢复了原色', restore:'还原了确认版', carry:'沿用了上版配色'};

function PartColors({parts, values, onSelect, selected}){
  return <div className="cs-parts">{parts.map(p => {
    const c=values[p.id];
    return <button key={p.id} aria-pressed={selected===p.id} title={p.name}
      onClick={()=>onSelect(p.id)}>
      <i className={'cs-chip'+(c?'':' blank')} style={{backgroundColor:c?.hex}}/>
      <span>{partName(p)}</span><small>{colorName(c)}</small>
    </button>;
  })}</div>;
}

function Chart({items, chosen, paint, part}){
  const [kind, setKind]=useState('');
  const [hover,setHover]=useState(null);
  const kinds=[...new Set(items.map(c=>c.material).filter(Boolean))];
  // Collapse only identical product/color records in the view. The chosen spool ID survives.
  const groups=new Map();
  for(const c of items.filter(c=>!kind || c.material===kind)){
    const key=JSON.stringify([c.source,c.hex,c.name,c.number,c.material,c.series]);
    if(!groups.has(key)||c.id===chosen?.id)groups.set(key,c);
  }
  const colors=Array.from(groups.values());
  const current=hover || items.find(c=>c.id===chosen?.id) || chosen;
  const picker=useRef(null);
  useEffect(()=>{
    const input=picker.current, apply=()=>paint(input.value);
    input.addEventListener('change',apply);
    return ()=>input.removeEventListener('change',apply);
  },[paint]);
  const desc=c=>[colorName(c),c.name!==colorName(c)?c.name:null,c.material,c.series,c.number,c.loaded,c.hex!==c.name?c.hex:null].filter(Boolean).join(' · ');
  return <section className="cs-chart">
    <div className="cs-row"><h2>选择颜色</h2>{kinds.length>0 &&
      <label className="cs-filter"><select aria-label="筛选耗材" value={kind}
        onChange={e=>{setKind(e.target.value);setHover(null)}}>
        <option value="">全部耗材</option>{kinds.map(k=><option key={k}>{k}</option>)}
      </select><ChevronDown size={14}/></label>}</div>
    <div className="cs-grid" onPointerLeave={()=>setHover(null)}>
      {colors.map(c=><button type="button" key={c.id} className="cs-swatch" title={desc(c)}
        aria-label={desc(c)} aria-pressed={c.id===chosen?.id}
        onPointerEnter={e=>e.pointerType!=='touch'&&setHover(c)} onFocus={()=>setHover(c)} onBlur={()=>setHover(null)}
        onClick={()=>{paint(c.id);setHover(null)}}>
        <i style={{background:c.hex}}/>{c.id===chosen?.id && <Check size={15} strokeWidth={3}/>}
        {c.loaded&&<b/>}
      </button>)}
      <label title="自定义设计色" className="cs-custom"><Plus size={19}/>
        <input type="color" aria-label="自定义设计色" ref={picker} defaultValue={chosen?.hex||'#506F60'}
          onClick={e=>{e.target.value=chosen?.hex||'#506F60'}}
        />
      </label>
    </div>
    <div className="cs-caption">{current?<><i className="cs-chip" style={{backgroundColor:current.hex}}/>
      <div><strong>{colorName(current)}</strong>
      <span>{[current.name!==colorName(current)?current.name:null,current.material,current.series,current.number,
        current.source==='reference'?'参考色 · 非库存':current.source==='custom'?'自定义设计色':current.loaded|| (current.source==='studio'?'Studio 常用色':current.source==='chart'?'本地色卡':current.unavailable?'库存待核对':'库存')].filter(Boolean).join(' · ')}</span></div></>:
      <span>{items.length?'点一下色块，给'+partName(part)+'换色。':'库存暂不可用，可点 ＋ 自定义设计色。'}</span>}</div>
  </section>;
}

export default function ColorStudio({id}){
  const base='/api/projects/'+encodeURIComponent(id)+'/colors';
  const [data,setData]=useState(null), [selected,select]=useState(null), [busy,setBusy]=useState(false);
  const [error,setError]=useState(''), [notice,setNotice]=useState(''), [frame,setFrame]=useState(0);
  const [original,setOriginal]=useState(false),[isolated,setIsolated]=useState(false);
  const [naming,setNaming]=useState(false), [title,setTitle]=useState('');
  const [open,setOpen]=useState(false), [audit,setAudit]=useState(null), [jobs,setJobs]=useState([]);
  const live=useRef(null), writing=useRef(false), csrf=useRef(null);
  function sync(next){
    const changed=live.current?.model_sha256!==next.model_sha256;
    live.current=next;setData(next);setAudit(null);
    select(old=>!changed&&next.parts.some(p=>p.id===old)?old:next.parts[0].id);
    if(changed){setIsolated(false);setOriginal(false)}
  }
  useEffect(()=>{
    let stopped=false,reading=false;
    let refreshed=0;
    async function update(){
      if(reading||writing.current||document.hidden)return;
      reading=true;
      try{
        const old=live.current;
        if(old && Date.now()-refreshed<30000 && (await requestJson(base+'/token')).token===old.token)return;
        const next=await requestJson(base);
        if(stopped||writing.current||live.current!==old)return;
        refreshed=Date.now();sync(next);setError('');
        if(old&&old.token!==next.token)setNotice(next.history.at(-1)?.actor==='agent'?'Agent 的更新已同步':'已同步最新设计');
      }catch(e){if(!stopped)setError(e.message)}
      finally{reading=false}
    }
    update();
    requestJson('/api/projects/'+encodeURIComponent(id)).then(p=>{if(!stopped)setJobs(p.prints||[])}).catch(()=>{});
    const timer=setInterval(update,4000);
    document.addEventListener('visibilitychange',update);
    return()=>{stopped=true;clearInterval(timer);document.removeEventListener('visibilitychange',update)};
  },[base]);
  useEffect(()=>{if(notice){const t=setTimeout(()=>setNotice(''),3200);return()=>clearTimeout(t)}},[notice]);
  async function save(action, changes={}){
    if(writing.current){setNotice('正在保存上一次修改，请稍后再选。');return;}
    writing.current=true;setBusy(true);setNotice('');setError('');
    try{
      if(!csrf.current)csrf.current=(await requestJson('/api/prepared/session')).csrf_token;
      const next=await requestJson(base,{method:'POST',headers:{'Content-Type':'application/json','X-PrintLab-CSRF':csrf.current},
        body:JSON.stringify({action,token:data.token,...changes})});
      sync(next);setOriginal(false);
      if(action==='snapshot'){setNaming(false);setTitle('');setNotice('已存为方案。')}
      if(action==='confirm')setNotice('配色已确认，Agent 可以读取。');
    }catch(e){
      csrf.current=null;setError(e.message);
      try{sync(await requestJson(base))}catch{}
    }finally{setBusy(false);writing.current=false}
  }
  if(!data)return <div className="cs-pending">{error||'正在读取配色…'} <a href={'#/projects/'+id}>返回项目</a></div>;
  const {parts,assignments:values,confirmed,history,palette,proposals}=data;
  const part=parts.find(p=>p.id===selected)||parts[0];
  const colors=Object.fromEntries(Object.entries(values).map(([k,v])=>[k,v.hex]));
  const complete=parts.every(p=>values[p.id]), locked=confirmed&&same(values,confirmed.assignments);
  const selectPart=key=>{select(key);setOriginal(false)};
  const canUndo=history.some(e=>e.before);
  const linked=jobs.filter(j=>j.revision===data.revision && j.artifact_sha256);
  const reference=palette.some(c=>c.source==='reference');
  const snap=palette.some(c=>c.source==='chart')&&!palette.some(c=>c.source==='stock');
  return <div className="color-studio">
    <header className="cs-bar">
      <a href={'#/projects/'+id} title="返回项目" aria-label="返回项目"><ArrowLeft size={20}/></a>
      <h1>{data.project_name}</h1><span className="cs-version">{data.revision==='concept'?'构思中':data.revision}</span>
      <span className="cs-spacer"/>
      <span className="cs-save" role="status">{busy?'保存中…':locked?'配色已确认':confirmed?'新草稿已保存':history.length?'草稿已保存':'等待配色'}</span>
      <button className="cs-tool" title="撤销" aria-label="撤销" disabled={busy||!canUndo} onClick={()=>save('undo')}><Undo2 size={18}/></button>
      <button className="cs-tool" aria-label="配色记录" title="配色记录" onClick={()=>setOpen(!open)}><History size={18}/></button>
      <button className="cs-confirm" disabled={busy||!complete||locked} onClick={()=>save('confirm')}><Check size={16}/>{locked?'已确认':'确认配色'}</button>
    </header>
    <div className="cs-work">
      <section className="cs-main">
        <div className="cs-scene">
          {data.model_url?<ColorModel url={data.model_url+'?v='+data.model_sha256} {...{colors,selected,isolated,frame,original}} up={data.up} onSelect={selectPart}/>:
            <div className="cs-concept"><div>{parts.map(p=><button key={p.id} aria-label={partName(p)} title={partName(p)} onClick={()=>selectPart(p.id)} style={{background:colors[p.id]||'var(--line)'}}/>)}</div>
            <p>先选配色，模型建好后再核对分件。</p></div>}
          <div className="cs-scene-top"><span><i className="cs-chip" style={{backgroundColor:values[part.id]?.hex}}/>{partName(part)}</span>
            {data.model_url&&<div>
              <button title="查看原色" aria-pressed={original} onClick={()=>setOriginal(!original)}><Eye size={15}/>{original?'返回配色':'原色'}</button>
              {parts.length>1&&<button title="单独预览部件" aria-pressed={isolated} onClick={()=>setIsolated(!isolated)}><Focus size={15}/>{isolated?'看整体':'单件'}</button>}
              <button title="重置视角" aria-label="重置视角" onClick={()=>{setFrame(frame+1);setIsolated(false)}}><RotateCcw size={15}/></button>
            </div>}
          </div>
          {data.model_url&&<p className="cs-hint">点选部件 · 拖动旋转 · 缩放查看</p>}
        </div>
        {(proposals.length>0||Object.keys(values).length>0)&&<section className="cs-suggestions">
          <div className="cs-row"><h2>配色方案</h2>
          {naming?<form onSubmit={e=>{e.preventDefault();if(title.trim())save('snapshot',{name:title.trim()})}}>
            <input autoFocus maxLength={40} value={title} onChange={e=>setTitle(e.target.value)} aria-label="方案名称" placeholder="给这套颜色起个名字"/>
            <button disabled={busy||!title.trim()}>保存</button><button type="button" onClick={()=>setNaming(false)} aria-label="取消"><X size={16}/></button>
          </form>:<button className="cs-add" disabled={busy||!Object.keys(values).length} onClick={()=>setNaming(true)}><Plus size={14}/>存为方案</button>}
          </div><div className="cs-choices">{proposals.map(r=><button type="button" key={r.id} disabled={busy}
            aria-pressed={same(values,r.assignments)} title={r.note||r.name} onClick={()=>save('apply',{proposal:r.id})}>
            <span className="cs-strip">{parts.map(p=><i key={p.id} style={{background:r.assignments[p.id]?.hex||'transparent'}}/>)}</span>
            {r.name}{same(values,r.assignments)&&<Check size={14}/>}</button>)}</div>
        </section>}
      </section>
      <aside className="cs-inspector">
        <div className="cs-row"><h2>选择部件</h2><span>{Object.keys(values).length} / {parts.length}</span></div>
        <PartColors {...{parts,values,selected}} onSelect={selectPart}/>
        {parts.length===1&&data.model_url&&<div className="cs-foot">模型只有一个分件，可整体换色。分区配色需要分别导出部件。</div>}
        <Chart items={palette} chosen={values[part.id]} paint={value=>save('paint',{assignments:{[part.id]:value}})} part={part}/>
        {confirmed&&!locked&&<button className="cs-link" onClick={()=>save('restore')}>还原已确认配色</button>}
        {data.previous&&<div className="cs-foot">上版配色已保留。<button className="cs-link" onClick={()=>save('carry')}>按同名部件沿用</button>
          <div className="cs-previous">{data.previous.parts.map(p=>{const c=(data.previous.confirmed||data.previous).assignments[p.id];
            return c?<span key={p.id}><i className="cs-chip" style={{background:c.hex}}/>{partName(p)} · {colorName(c)}</span>:null})}</div></div>}
        {Object.values(values).some(c=>c.unavailable)&&<p className="cs-foot">部分色卡的库存已有变化，请重新核对。</p>}
        <div className="cs-foot">{reference?'参考色仅供设计，尚未匹配库存。':snap?'本地色卡仅供试色。':''}确认只保存设计，不会启动打印。</div>
        {locked&&linked.length>0&&<div className="cs-foot"><button className="cs-link" onClick={async()=>{
          try{setAudit(await requestJson(base+'/check/'+encodeURIComponent(linked[0].id)))}catch(e){setError(e.message)}
        }}>核对最近切片用色</button>{audit&&<p>{audit.message}</p>}</div>}
      </aside>
    </div>
    {(error||notice)&&<button className="cs-toast" role="alert" onClick={()=>{setNotice('');setError('')}}>{error||notice}<X size={14}/></button>}
    {open&&<div className="cs-screen" onClick={()=>setOpen(false)}><aside className="cs-log" onClick={e=>e.stopPropagation()}>
      <div className="cs-row"><h2>配色记录</h2><button aria-label="关闭记录" onClick={()=>setOpen(false)}><X size={19}/></button></div>
      {history.length===0&&<p>还没有配色改动。</p>}
      {[...history].reverse().map(h=><article key={h.at}><strong>{h.actor==='agent'?'Agent':'工作台'}{verbs[h.action]}{h.name?' · '+h.name:''}</strong>
        <span>{new Date(h.at).toLocaleString('zh-CN')}</span>{h.note&&<p>{h.note}</p>}</article>)}
      <button className="cs-link" onClick={()=>{save('reset');setOpen(false)}}>清空草稿颜色</button>
    </aside></div>}
  </div>;
}
