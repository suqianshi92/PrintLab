import React from 'react';
import {RefreshCw,Package,Info,Clock3} from 'lucide-react';
import {materialDisplayColor,materialEnglishLabel,deviceRemainingLabel,inventoryRemainingLabel} from './presentation';
import './materials.css';

const states={loaded:'已装料',empty:'空槽',identifying:'识别中',unidentified:'已装 · 信息未识别',unknown:'状态未知'};
const stamp=value=>{if(value==null)return '未知';const n=typeof value==='number'?value*1000:value;const d=new Date(n);return Number.isNaN(+d)?'未知':d.toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})};

function ManualFeed({device}) {
 const {colors=[],plate}=device.manual_feed;
 const tray=device.printer?.vt_tray?.find(t=>t.id===254);
 const rgba=tray?.tray_color?.replace(/^#/,'');
 const swatch=rgba&&/^[0-9a-f]{6}([0-9a-f]{2})?$/i.test(rgba)?'#'+rgba.slice(0,6).toUpperCase():null;
 const named=colors.find(c=>c.color===swatch&&c.profile_id===tray?.tray_info_idx);
 return <section className="material-slots-section" aria-label="手动供料">
  <div className="section-heading"><div><span className="eyebrow">BAMBU STUDIO</span><h2>手动供料</h2></div></div>
  <div className="manual-feed-line"><span>外挂料盘 · 单喷嘴</span>
   <span>登记板型  {plate==='Supertack Plate'?'增稳低温打印板':plate||'未登记'}</span>
   <span>设备报告{device.stale?'（旧）':''}  {swatch&&<i className="manual-swatch" style={{background:swatch}}/>}
    {named?[named.material,named.name].join(' '):[tray?.tray_type,swatch].filter(Boolean).join(' ')||'未知'}</span>
  </div>
  <h3>常用配色</h3>
  <div className="manual-palette">{colors.map(c=><div key={c.profile_id+c.color}>
   <i className="manual-swatch" style={{background:c.color}}/><div><strong>{c.name}</strong><small>{c.material} · {c.color}</small></div>
  </div>)}</div>
  <p className="material-support-note">可在 Studio 工程中增减颜色。设备记录仅供参考，按每盘换料计划备料。</p>
 </section>;
}

export function AMSSlots({device,onRefresh}) {
 if(device?.manual_feed) return <ManualFeed device={device}/>;
 const data=device?.material_slots,modules=data?.modules||[];
 return <section className="material-slots-section" aria-label="当前供料"><div className="section-heading"><div><span className="eyebrow">LOADED MATERIALS</span><h2>当前装料</h2></div>{onRefresh&&<button className="button secondary" onClick={onRefresh}><RefreshCw size={16}/>刷新装料</button>}</div>
 <div className="material-read-time"><Clock3 size={16}/><span>读取 {stamp(data?.observed_at||device?.updated_at)} · 设备数据 {stamp(modules.length?data?.source_timestamp:device?.telemetry_at)}{(modules.length?!data?.fresh:device?.stale!==false)?' · 已过期或时间未知':''}</span></div>
 {device?.external_spool&&<div className="material-ams-module"><h3>外挂单卷</h3><article className="material-slot-card"><header><strong>{device.external_spool.name||'未装料'}</strong><span className="status">{device.external_spool.loaded?'用户确认已装料':'用户确认已卸料'}</span></header><p>{device.external_spool.material||''}{device.external_spool.inventory_id!=null?` · 库存料卷 ${device.external_spool.inventory_id}`:''}</p><p>确认于 {stamp(device.external_spool.confirmed_at)} · 实际余量未知</p><p>换料或卸料后请告诉助手；此记录不是设备自动识别。</p></article></div>}
 {modules.length?modules.map(module=><div className="material-ams-module" key={module.name}><h3>{module.name}</h3><div className="material-slot-grid">{module.slots.map(slot=><article className={`material-slot-card slot-${slot.state}`} key={slot.slot_number}><header><strong>槽位 {slot.slot_number}</strong><span className="status">{states[slot.state]||states.unknown}</span></header><div className="material-slot-identity"><span className="material-color-dot" style={{background:materialDisplayColor(slot).hex}}/><h4>{slot.english_label||'Material not identified'}</h4></div><p className="material-part-number">{slot.material_number?`料号 ${slot.material_number}`:'料号待核实'}{slot.spool_id!=null?` · 料卷 ${slot.spool_id}`:''}</p><p className="material-slot-route">{slot.route?.text||'喷嘴路线待核实'}</p><p className="material-report">{deviceRemainingLabel(slot)}</p><details className="material-diagnostic"><summary>槽位诊断</summary><dl><div><dt>设备 AMS / tray</dt><dd>{slot.diagnostics?.ams_id??'—'} / {slot.diagnostics?.tray_id??'—'}</dd></div><div><dt>物理挤出机编号</dt><dd>{slot.diagnostics?.physical_extruder_id??'未知'}</dd></div><div><dt>设备状态码</dt><dd>{slot.diagnostics?.reported_state??'未知'}</dd></div><div><dt>台账关联核对</dt><dd>{slot.assignment_matches?'系列/色值一致':'未知或有差异'}</dd></div></dl></details></article>)}</div></div>):!device?.external_spool&&<div className="material-data-empty"><Package size={26}/><p>暂无已确认装料；外挂单卷可在装料后告诉助手，不需要 AMS。</p></div>}
 <p className="material-support-note"><Info size={16}/><span>{data?.note||'按实际料位和喷嘴路线找料。'}设备报告100%也不表示打印后仍为满卷。</span></p></section>;
}

export function MaterialInventory({inventory}) {
 const items=inventory?.items||[],uncertain=items.some(m=>m.possible_duplicate_ids?.length);
 return <div className="material-inventory-section"><div className="material-read-time"><Clock3 size={16}/><span>台账读取 {stamp(inventory?.updated_at)} · 料卷记录与当前装料分开展示</span></div>
 {uncertain&&<p className="material-identity-warning"><Info size={18}/><span>RFID和手工记录可能对应同一卷，尚未核实。保留独立记录，不合并或合计可用克数。</span></p>}
 {items.length?<div className="material-ledger-grid">{items.map((m,i)=>{const color=materialDisplayColor(m);return <article className="material-ledger-card" key={m.id??i}><div className="material-ledger-heading"><div className="spool-swatch" style={{'--spool':color.hex}}><span/></div><div><h3>{materialEnglishLabel(m)}</h3><p>{m.material_number?`料号 ${m.material_number}`:'料号待核实'}{m.id!=null?` · 料卷 ${m.id}`:''}</p>{color.approximate&&<p className="material-muted">屏幕近似色</p>}</div></div><p className="material-actual-unknown">实际余量未知</p><p className="material-ledger-estimate">{inventoryRemainingLabel(m)}</p>{m.identity_note&&<p className="material-identity-note">{m.identity_note}</p>}<details className="material-ledger-evidence"><summary>查看余量依据</summary><dl><div><dt>台账来源</dt><dd>{m.data_origin==='rfid_auto'?'RFID自动记录':m.data_origin==='manual'?'手工登记':m.data_origin||'未知'}</dd></div><div><dt>标称净重</dt><dd>{m.label_weight>0?`${m.label_weight} g`:'未知'}</dd></div></dl>{m.measurement&&<p>称重快照：{m.measurement.net_weight} g · {stamp(m.measurement.at)}，不保证此后没有消耗。</p>}{m.historical_baseline&&<p>历史起点：{m.historical_baseline.remaining_percent}% · {stamp(m.historical_baseline.at)}，仅作当时记录。</p>}<p>余量以接口读数与来源为准；不逐次要求报克数，不按补做切片人工扣料。</p></details></article>})}</div>:<div className="material-data-empty"><Package size={26}/><p>{inventory?.state==='online'?'没有可显示的料卷记录；不表示没有耗材。':'暂时无法读取耗材台账。'}</p></div>}
 <p className="material-support-note"><Info size={16}/><span>台账中的克数/百分比是估算，不是称重结果；实际余量缺失时保持未知。Bambuddy原生自动追踪继续保留。</span></p></div>;
}
