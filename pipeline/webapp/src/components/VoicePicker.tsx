import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type VoiceInfo, type Character } from '../api';
import { Chip, notify } from '../ui';

type Tab = 'library' | 'clone';

const GENDERS: [string, string][] = [['全部', ''], ['男', 'male'], ['女', 'female']];
const AGES = ['全部', '儿童', '少年', '青年', '中年', '老年'];
const LANGS = ['全部', '中文', '英语', '粤语', '四川话', '河南话', '长沙话'];
const MODELS = ['全部', '2.0', '3.0'];

function genderLabel(g?: string) {
  return g === 'male' ? '男' : g === 'female' ? '女' : (g || '—');
}

export default function VoicePicker({ character, onVoiceChange, disabled }: {
  character: Character;
  onVoiceChange: (voice: Record<string, string>) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<Tab>('library');

  const [keyword, setKeyword] = useState('');
  const [gender, setGender] = useState('');
  const [ageGroup, setAgeGroup] = useState('');
  const [language, setLanguage] = useState('');
  const [model, setModel] = useState('');

  const [volcano, setVolcano] = useState<VoiceInfo[]>([]);
  const [custom, setCustom] = useState<VoiceInfo[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const reqSeq = useRef(0);

  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewingId, setPreviewingId] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement>(null);

  // 克隆相关
  const [cloneName, setCloneName] = useState('');
  const [cloneFile, setCloneFile] = useState<File | null>(null);
  const [cloneText, setCloneText] = useState('');
  const [cloning, setCloning] = useState(false);

  const voice = character.voice || {};
  const currentVoiceId = voice.voice_id || '';

  const search = useCallback(async () => {
    const seq = ++reqSeq.current;
    setLoading(true);
    try {
      const data = await api.listVoices({
        keyword: keyword.trim() || undefined,
        gender: gender || undefined,
        language: language || undefined,
        age_group: ageGroup || undefined,
        model: model || undefined,
      });
      if (seq !== reqSeq.current) return;
      setVolcano(data.volcano || []);
      setCustom(data.custom || []);
      setTotal(data.total ?? (data.volcano || []).length);
      setLoadError(data.error || null);
    } catch (e) {
      if (seq === reqSeq.current) setLoadError(String((e as Error)?.message || e));
    }
    if (seq === reqSeq.current) setLoading(false);
  }, [keyword, gender, ageGroup, language, model]);

  useEffect(() => {
    if (!open) return;
    setPreviewUrl(null);
    const t = setTimeout(search, 300);
    return () => clearTimeout(t);
  }, [open, search]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open]);

  function pickVolcano(v: VoiceInfo) {
    if (!v.voice_type) return;
    onVoiceChange({
      ...voice,
      voice_id: v.voice_type,
      voice_name: v.name || '',
      gender: v.gender || voice.gender || '',
      voice_method: 'volcano',
      clone_audio_path: '',
      clone_text: '',
    });
    setOpen(false);
  }

  function pickCustom(v: VoiceInfo) {
    if (!v.voice_id) return;
    onVoiceChange({ ...voice, voice_id: v.voice_id, voice_name: v.name || '', gender: v.gender || voice.gender || '' });
    setOpen(false);
  }

  async function previewVoice(voiceType: string) {
    setPreviewingId(voiceType);
    setPreviewUrl(null);
    try {
      const result = await api.previewVoice(voiceType, '你好，我是这个角色的专属配音，听听看效果怎么样。');
      setPreviewUrl(result.url || result.media_url);
      setTimeout(() => audioRef.current?.play().catch(() => {}), 120);
    } catch (e) {
      notify(`试听失败：${(e as Error)?.message || e}`, 'err');
    }
    setPreviewingId(null);
  }

  async function doClone() {
    if (!cloneName.trim() || !cloneFile) return;
    setCloning(true);
    try {
      const uploadFd = new FormData();
      uploadFd.append('file', cloneFile);
      uploadFd.append('prefix', 'pipeline/clone_audio/');
      const uploadResp = await fetch('/api/pipeline/upload', { method: 'POST', body: uploadFd });
      const uploadResult = await uploadResp.json();
      if (!uploadResult.path) throw new Error('上传失败');

      onVoiceChange({
        ...voice,
        voice_id: `clone:${cloneName.trim()}`,
        voice_name: cloneName.trim(),
        voice_method: 'cosyvoice_zero_shot',
        clone_audio_path: uploadResult.path,
        clone_text: cloneText.trim(),
        gender: voice.gender || '',
      });
      setCloneName('');
      setCloneFile(null);
      setCloneText('');
      setOpen(false);
    } catch (e) {
      notify(`克隆失败：${(e as Error)?.message || e}`, 'err');
    }
    setCloning(false);
  }

  function clearVoice() {
    onVoiceChange({ ...voice, voice_id: '', voice_name: '' });
  }

  const isClone = (voice.voice_method || '').includes('cosyvoice') || currentVoiceId.startsWith('clone:');
  const voiceLabel = isClone
    ? `🎙 ${voice.clone_audio_path ? (voice.voice_name || '声音克隆') : currentVoiceId.replace('clone:', '')}`
    : (voice.voice_name || currentVoiceId);

  return (
    <div>
      <div className="kv" style={{ gridTemplateColumns: '62px 1fr', alignItems: 'center' }}>
        <b>配音</b>
        <span style={{ display: 'flex', gap: 6, alignItems: 'center', flexWrap: 'wrap' }}>
          {voiceLabel ? (
            <>
              <Chip kind="ok" title={currentVoiceId}>{voiceLabel}</Chip>
              <button className="sm" title="打开音色弹窗重新挑选" onClick={() => setOpen(true)} disabled={disabled}>更换</button>
              <button className="sm" title="清除该角色的配音设置" onClick={clearVoice} disabled={disabled}>清除</button>
            </>
          ) : (
            <>
              <span className="muted small">未选择</span>
              <button className="sm" title="打开音色弹窗，按性别/年龄段/语种挑选" onClick={() => setOpen(true)} disabled={disabled}>选择配音</button>
            </>
          )}
        </span>
      </div>

      {open && (
        <div className="modal-mask" onMouseDown={(e) => { if (e.target === e.currentTarget) setOpen(false); }}>
          <div className="voice-modal" role="dialog" aria-label="选择配音">
            <div className="vm-head">
              <b>选择配音</b>
              <span className="dim small">{character.name || character.char_id}</span>
              <span className="spacer" style={{ flex: 1 }} />
              <button className="ghost sm" title="关闭（Esc）" onClick={() => setOpen(false)}>✕</button>
            </div>

            <div className="vm-body">
              <div className="vm-tabs">
                <button className={`sm ${tab === 'library' ? 'on' : ''}`} onClick={() => setTab('library')}>🔊 音色库</button>
                <button className={`sm ${tab === 'clone' ? 'on' : ''}`} onClick={() => setTab('clone')}>🎙 声音克隆{custom.length ? `（${custom.length}）` : ''}</button>
                <span className="spacer" style={{ flex: 1 }} />
                {tab === 'library' && <span className="dim small">{loading ? '查询中…' : `共 ${total} 个音色`}</span>}
              </div>

              {tab === 'library' && (
                <>
                  <div className="vm-filters">
                    <input
                      placeholder="搜索名称 / voice_type / 描述"
                      value={keyword}
                      onChange={(e) => setKeyword(e.target.value)}
                    />
                    <select value={gender} title="按性别筛选" onChange={(e) => setGender(e.target.value)}>
                      {GENDERS.map(([label, val]) => <option key={val} value={val}>{val ? label : '性别：全部'}</option>)}
                    </select>
                    <select value={ageGroup} title="按年龄段筛选" onChange={(e) => setAgeGroup(e.target.value)}>
                      {AGES.map((a) => <option key={a} value={a === '全部' ? '' : a}>{a === '全部' ? '年龄：全部' : a}</option>)}
                    </select>
                    <select value={language} title="按语种筛选" onChange={(e) => setLanguage(e.target.value)}>
                      {LANGS.map((l) => <option key={l} value={l === '全部' ? '' : l}>{l === '全部' ? '语种：全部' : l}</option>)}
                    </select>
                    <select value={model} title="按 TTS 模型版本筛选" onChange={(e) => setModel(e.target.value)}>
                      {MODELS.map((m) => <option key={m} value={m === '全部' ? '' : m}>{m === '全部' ? '模型：全部' : `TTS ${m}`}</option>)}
                    </select>
                  </div>
                  {loadError && <div className="blockers">{loadError}</div>}
                  <div className="vm-list">
                    {loading && volcano.length === 0 && <div className="dim small" style={{ padding: 14 }}>加载中…</div>}
                    {!loading && !loadError && volcano.length === 0 && <div className="dim small" style={{ padding: 14 }}>没有匹配的音色，换个条件试试。</div>}
                    {volcano.map((v) => {
                      const cur = v.voice_type === currentVoiceId;
                      return (
                        <div key={v.voice_type} className={`vm-row ${cur ? 'cur' : ''}`}>
                          <div className="grow">
                            <span className="name">{v.name} {cur && <Chip kind="ok">当前</Chip>}</span>
                            <span className="meta">
                              {genderLabel(v.gender)} · {v.age_group || '—'} · TTS {v.model || '—'} · {v.language || '—'}
                              {v.description ? ` · ${v.description}` : ''}
                            </span>
                            <span className="voice-type" title={v.voice_type}>{v.voice_type}</span>
                          </div>
                          <button
                            className="ghost sm"
                            title="用这个音色合成一段示例"
                            disabled={previewingId !== null}
                            onClick={() => previewVoice(v.voice_type)}
                          >{previewingId === v.voice_type ? '⏳ 合成中' : '▶ 试听'}</button>
                          <button
                            className="sm"
                            title={cur ? '已在使用' : '选为这个角色的配音'}
                            disabled={cur}
                            onClick={() => pickVolcano(v)}
                          >{cur ? '已选' : '选用'}</button>
                        </div>
                      );
                    })}
                  </div>
                </>
              )}

              {tab === 'clone' && (
                <div style={{ flex: 1, minHeight: 0, overflowY: 'auto', display: 'flex', flexDirection: 'column', gap: 10 }}>
                  <div className="vm-list" style={{ flex: 'none', maxHeight: 240 }}>
                    {custom.length === 0 && <div className="dim small" style={{ padding: 14 }}>暂无自定义音色，直接在下方上传参考音克隆。</div>}
                    {custom.map((v) => {
                      const cur = (v.voice_id || '') === currentVoiceId;
                      return (
                        <div key={v.voice_id} className={`vm-row ${cur ? 'cur' : ''}`}>
                          <div className="grow">
                            <span className="name">{v.name || v.voice_id}</span>
                            <span className="meta">{genderLabel(v.gender)} · 参考音克隆</span>
                          </div>
                          <button className="sm" disabled={cur} onClick={() => pickCustom(v)}>{cur ? '已选' : '选用'}</button>
                        </div>
                      );
                    })}
                  </div>
                  <div className="clone-form">
                    <div className="dim small">上传一段干净的人声参考音，克隆成这个角色专属音色。</div>
                    <input type="text" placeholder="音色名称（必填）" value={cloneName} onChange={(e) => setCloneName(e.target.value)} />
                    <input type="file" accept="audio/*" title="选择参考音频文件" onChange={(e) => setCloneFile(e.target.files?.[0] || null)} />
                    <textarea placeholder="参考音频中说的文字（可选，填了克隆更像）" value={cloneText} onChange={(e) => setCloneText(e.target.value)} rows={2} />
                    <button
                      className="primary sm"
                      disabled={cloning || !cloneName.trim() || !cloneFile}
                      title={!cloneName.trim() || !cloneFile ? '需要填写名称并选择音频文件' : '上传参考音并配置为克隆配音'}
                      onClick={doClone}
                    >{cloning ? '⏳ 克隆中…' : '开始克隆'}</button>
                  </div>
                </div>
              )}
            </div>

            {previewUrl && (
              <div className="vm-foot">
                <span className="dim small">试听</span>
                <audio ref={audioRef} src={previewUrl} controls style={{ flex: 1 }} />
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
