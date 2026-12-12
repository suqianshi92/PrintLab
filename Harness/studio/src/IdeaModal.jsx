import React, {useEffect, useRef, useState} from 'react';
import {ArrowRight, Check, Copy, X} from 'lucide-react';
import {requestJson} from './request-json';
import './idea.css';

const storageKey = 'printlab-pending-project-v1';
const empty = {name: '', kind: 'functional', purpose: '', note: ''};
let inMemory = null;

// Keep only a submitted, unconfirmed request in this tab. Never auto-submit on restore.
export function pendingIdea() {
  if (window.top !== window.self) return null;
  if (inMemory) return inMemory;
  try {
    const saved = JSON.parse(sessionStorage.getItem(storageKey));
    if (saved && typeof saved.request_id === 'string' && ['functional', 'sculpture'].includes(saved.kind)
        && ['name', 'purpose', 'note'].every(key => typeof saved[key] === 'string')) return saved;
  } catch { /* Storage may be disabled. */ }
  return null;
}

function remember(record) {
  inMemory = record;
  try {
    if (record) sessionStorage.setItem(storageKey, JSON.stringify(record));
    else sessionStorage.removeItem(storageKey);
    return true;
  } catch {
    return false;
  }
}

function requestId() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID();
  if (!globalThis.crypto?.getRandomValues) throw Error('当前浏览器无法生成请求编号，请换用其他浏览器。');
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64;
  bytes[8] = (bytes[8] & 63) | 128;
  const hex = Array.from(bytes, x => x.toString(16).padStart(2, '0')).join('');
  return [hex.slice(0, 8), hex.slice(8, 12), hex.slice(12, 16), hex.slice(16, 20), hex.slice(20)].join('-');
}

export default function IdeaModal({onClose, onCreated}) {
  const [draft, setDraft] = useState(() => pendingIdea() || empty);
  const [copied, setCopied] = useState(false);
  const [fallback, setFallback] = useState(false);
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [volatile, setVolatile] = useState(false);
  const dialog = useRef(null);
  const submitting = useRef(false);
  const topLevel = window.top === window.self;
  const pending = !!draft.request_id;
  const locked = saving || pending;
  const {name, kind, purpose, note} = draft;
  const prompt = `在 PrintLab 新建一个项目：${name.trim()}。
类型：${kind === 'sculpture' ? '造型' : '实用品'}。
用途：${purpose.trim() || '请和我一起明确'}
尺寸、材料或参考：${note.trim() || '待讨论'}
请先加载当前 PrintLab 工作空间的 AGENTS.md 和已有项目，核对是否已有对应作品。新作品使用 printlab new "<项目名>" --kind ${kind} 创建，记录项目 ID、需求和 Review/team.md 分工，再按已确认阶段推进外形、建模与预览。收尾用 printlab handoff 保存交接。打印按具体任务确认。`;

  useEffect(() => {
    const element = dialog.current;
    element.showModal();
    element.querySelector('[data-first]')?.focus();
    return () => element.close();
  }, []);

  function edit(changes) {
    setDraft({...draft, ...changes});
    setError('');
    setCopied(false);
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(prompt);
      setCopied(true);
    } catch {
      setFallback(true);
    }
  }

  async function create(event) {
    event.preventDefault();
    if (!topLevel || submitting.current || !name.trim()) return;
    if (!/[\p{L}\p{N}]/u.test(name)) {
      setError('请在项目名称中填写文字或数字。');
      return;
    }
    submitting.current = true;
    setSaving(true);
    setError('');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 15000);
    try {
      const record = pending ? draft : {...draft, request_id: requestId()};
      // Persist before either network request. A lost response may hide a successful save.
      setVolatile(!remember(record));
      setDraft(record);
      const session = await requestJson('/api/prepared/session', {signal: controller.signal});
      const project = await requestJson('/api/projects', {
        method: 'POST', signal: controller.signal,
        headers: {'Content-Type': 'application/json', 'X-PrintLab-CSRF': session.csrf_token},
        body: JSON.stringify({
          request_id: record.request_id, name: name.trim(), kind, summary: purpose.trim(),
          brief: [purpose.trim(), note.trim()].filter(Boolean).join('\n\n'),
        }),
      });
      if (!/^P\d{3,}$/.test(project.id)) throw new TypeError();
      remember(null);
      onCreated(project.id);
    } catch (cause) {
      const interrupted = cause instanceof TypeError || cause.name === 'AbortError';
      setError(interrupted ? '连接中断，未收到保存结果。' : cause.message);
    } finally {
      clearTimeout(timeout);
      submitting.current = false;
      setSaving(false);
    }
  }

  function discardRetry() {
    remember(null);
    edit({request_id: undefined});
    setVolatile(false);
  }

  return <dialog className="modal idea-dialog" ref={dialog} aria-labelledby="idea-title"
    onCancel={event => {event.preventDefault(); if (!submitting.current) onClose();}}
    onClick={event => {
      if (event.target !== dialog.current || submitting.current) return;
      const rect = dialog.current.getBoundingClientRect();
      if (event.clientX < rect.left || event.clientX > rect.right ||
          event.clientY < rect.top || event.clientY > rect.bottom) onClose();
    }}>
    <div className="modal-heading">
      <h2 id="idea-title">让一个想法开始</h2>
      <button className="icon-button" aria-label="关闭" disabled={saving} onClick={onClose}><X size={20}/></button>
    </div>
    <form onSubmit={create}>
      <p className="modal-intro">{topLevel
        ? '保存到本机项目图册，或复制需求到对话。尺寸和参考图可以稍后补充。'
        : '可复制需求到对话。要直接创建项目，请独立打开工作台。'}</p>
      <label className="field">想做什么
        <input data-first={!pending || undefined} value={name} required maxLength={120} readOnly={locked}
          onChange={event => edit({name: event.target.value})} placeholder="例如：桌边耳机挂钩"/>
      </label>
      <fieldset className="idea-kind" disabled={locked}>
        <legend>项目类型</legend>
        {[['functional', '实用品'], ['sculpture', '造型']].map(([id, label]) =>
          <label key={id}><input type="radio" name="kind" value={id} checked={kind === id}
            onChange={() => edit({kind: id})}/>{label}</label>)}
      </fieldset>
      <label className="field">它要解决什么问题
        <textarea value={purpose} readOnly={locked} maxLength={2000} rows={2} onChange={event => edit({purpose: event.target.value})}
          placeholder="怎么使用，放在哪里，需要承受什么……"/>
      </label>
      <label className="field">已知尺寸或参考
        <textarea value={note} readOnly={locked} maxLength={4000} rows={2} onChange={event => edit({note: event.target.value})}
          placeholder="可以稍后在对话中补照片和尺寸"/>
      </label>
      {fallback && <label className="field">复制下面的内容到对话
        <textarea readOnly value={prompt} rows={5} onFocus={event => event.target.select()}/>
      </label>}
      {!saving && (error || pending) && <div className="idea-feedback" role="alert">
        {error && <p>{error}</p>}
        {pending && <>
          <p>重试会沿用原请求。若项目已保存，会直接打开它。</p>
          {volatile && <p>浏览器未允许暂存。请在刷新前重试。</p>}
          <button type="button" className="text-link" onClick={discardRetry}>放弃本次重试，返回编辑</button>
        </>}
      </div>}
      <div className="idea-actions">
        <button type="button" className="button secondary" disabled={!name.trim() || saving} onClick={copy}>
          {copied ? <Check size={16}/> : <Copy size={16}/>}{copied ? '已复制，回到对话粘贴' : '复制需求到对话'}
        </button>
        {topLevel && <button type="submit" data-first={pending || undefined} className="button primary" disabled={!name.trim() || saving}>
          {saving ? '正在保存…' : pending ? '重新连接并重试' : '创建项目'}<ArrowRight size={16}/>
        </button>}
      </div>
      <p className="fine-print">创建项目只保存需求，不会启动打印。</p>
    </form>
  </dialog>;
}
