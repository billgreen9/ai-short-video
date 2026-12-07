import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type VoiceInfo, type Character } from '../api';
import { Chip } from '../ui';

type Tab = 'volcano' | 'clone';

type Props = {
  character: Character;
  onVoiceChange: (voice: Record<string, string>) => void;
  disabled?: boolean;
};

export default function VoicePicker({ character, onVoiceChange, disabled }: Props) {
  const [open, setOpen] = useState(false);
  const [tab, setTab] = useState<Tab>('volcano');
  const [volcano, setVolcano] = useState<VoiceInfo[]>([]);
  const [custom, setCustom] = useState<VoiceInfo[]>([]);
  const [loading, setLoading] = useState(false);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [filter, setFilter] = useState('');
  const audioRef = useRef<HTMLAudioElement>(null);

  // 克隆相关
  const [cloneName, setCloneName] = useState('');
  const [cloneFile, setCloneFile] = useState<File | null>(null);
  const [cloneText, setCloneText] = useState('');
  const [cloning, setCloning] = useState(false);

  const voice = character.voice || {};
  const currentVoiceId = voice.voice_id || '';

  const loadVoices = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listVoices();
      setVolcano(data.volcano || []);
      setCustom(data.custom || []);
    } catch {
      // ignore
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    if (open && volcano.length === 0) loadVoices();
  }, [open, volcano.length, loadVoices]);

  const filteredVolcano = volcano.filter((v) => {
    if (!filter) return true;
    const q = filter.toLowerCase();
    return (
      v.name.toLowerCase().includes(q) ||
      v.voice_type.toLowerCase().includes(q) ||
      (v.gender || '').toLowerCase().includes(q)
    );
  });

  const filteredCustom = custom.filter((v) => {
    if (!filter) return true;
    const q = filter.toLowerCase();
    return (
      (v.name || '').toLowerCase().includes(q) ||
      (v.voice_id || '').toLowerCase().includes(q)
    );
  });

  async function selectVoice(v: VoiceInfo) {
    const voiceId = v.voice_type || v.voice_id || '';
    if (!voiceId) return;
    onVoiceChange({
      ...voice,
      voice_id: voiceId,
      gender: v.gender || voice.gender || '',
    });
  }

  async function previewVoice(voiceType: string) {
    setPreviewing(true);
    setPreviewUrl(null);
    try {
      const result = await api.previewVoice(voiceType, '你好，我是这个角色的专属配音，听听看效果怎么样。');
      setPreviewUrl(result.url || result.media_url);
      setTimeout(() => audioRef.current?.play(), 100);
    } catch {
      // ignore
    }
    setPreviewing(false);
  }

  async function doClone() {
    if (!cloneName.trim() || !cloneFile) return;
    setCloning(true);
    try {
      // 上传音频文件到服务器
      const uploadFd = new FormData();
      uploadFd.append('file', cloneFile);
      uploadFd.append('prefix', 'pipeline/clone_audio/');
      const uploadResp = await fetch('/api/pipeline/upload', { method: 'POST', body: uploadFd });
      const uploadResult = await uploadResp.json();
      if (!uploadResult.path) throw new Error('上传失败');

      // 设置 voice 配置：voice_method=cosyvoice_zero_shot, clone_audio_path, clone_text
      onVoiceChange({
        ...voice,
        voice_id: `clone:${cloneName.trim()}`,
        voice_method: 'cosyvoice_zero_shot',
        clone_audio_path: uploadResult.path,
        clone_text: cloneText.trim(),
        gender: voice.gender || '',
      });
      setCloneName('');
      setCloneFile(null);
      setCloneText('');
    } catch {
      // ignore
    }
    setCloning(false);
  }

  function clearVoice() {
    onVoiceChange({ ...voice, voice_id: '' });
  }

  const currentVoice = volcano.find((v) => v.voice_type === currentVoiceId)
    || custom.find((v) => v.voice_id === currentVoiceId);
  const isClone = (voice.voice_method || '').includes('cosyvoice') || currentVoiceId.startsWith('clone:');
  const voiceLabel = isClone
    ? `🎙 ${voice.clone_audio_path ? '声音克隆' : currentVoiceId.replace('clone:', '')}`
    : currentVoice?.name || currentVoiceId;

  return (
    <div style={{ position: 'relative' }}>
      <div className="kv" style={{ gridTemplateColumns: '62px 1fr', alignItems: 'center' }}>
        <b>配音</b>
        <span style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          {currentVoice || isClone ? (
            <>
              <Chip kind="ok">{voiceLabel}</Chip>
              <button className="small" onClick={() => setOpen(!open)} disabled={disabled}>
                {open ? '收起' : '更换'}
              </button>
              <button className="small" onClick={clearVoice} disabled={disabled}>清除</button>
            </>
          ) : (
            <>
              <span className="muted small">未选择</span>
              <button className="small" onClick={() => setOpen(!open)} disabled={disabled}>选择配音</button>
            </>
          )}
        </span>
      </div>

      {open && (
        <div style={{
          marginTop: 8,
          border: '1px solid var(--border, #333)',
          borderRadius: 6,
          padding: 10,
          background: 'var(--card-bg, #1a1a1a)',
        }}>
          {/* Tabs */}
          <div style={{ display: 'flex', gap: 8, marginBottom: 8 }}>
            <button
              className={tab === 'volcano' ? 'active' : ''}
              onClick={() => setTab('volcano')}
              style={{ flex: 1, padding: '4px 8px', fontSize: 12 }}
            >
              火山音色 ({volcano.length})
            </button>
            <button
              className={tab === 'clone' ? 'active' : ''}
              onClick={() => setTab('clone')}
              style={{ flex: 1, padding: '4px 8px', fontSize: 12 }}
            >
              声音克隆 ({custom.length})
            </button>
          </div>

          {/* Search */}
          <input
            type="text"
            placeholder="搜索音色..."
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
            style={{ width: '100%', marginBottom: 8, padding: '4px 8px', fontSize: 12 }}
          />

          {loading ? (
            <div className="muted small">加载中...</div>
          ) : tab === 'volcano' ? (
            <div style={{ maxHeight: 240, overflowY: 'auto' }}>
              {filteredVolcano.map((v) => (
                <div
                  key={v.voice_type}
                  style={{
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    padding: '4px 6px',
                    borderRadius: 4,
                    background: v.voice_type === currentVoiceId ? 'var(--accent-bg, #2a3a4a)' : 'transparent',
                    marginBottom: 2,
                  }}
                >
                  <div style={{ flex: 1, minWidth: 0 }}>
                    <div style={{ fontSize: 12, fontWeight: v.voice_type === currentVoiceId ? 600 : 400 }}>
                      {v.name}
                    </div>
                    <div className="muted" style={{ fontSize: 10 }}>
                      {v.gender === 'male' ? '男' : v.gender === 'female' ? '女' : v.gender} · {v.voice_type}
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 4, flexShrink: 0 }}>
                    <button
                      className="small"
                      onClick={() => previewVoice(v.voice_type)}
                      disabled={previewing}
                      title="试听"
                    >
                      {previewing ? '...' : '▶'}
                    </button>
                    <button
                      className="small"
                      onClick={() => selectVoice(v)}
                      disabled={v.voice_type === currentVoiceId}
                    >
                      {v.voice_type === currentVoiceId ? '✓' : '选'}
                    </button>
                  </div>
                </div>
              ))}
              {filteredVolcano.length === 0 && <div className="muted small">无匹配音色</div>}
            </div>
          ) : (
            <div>
              {/* 克隆列表 */}
              <div style={{ maxHeight: 120, overflowY: 'auto', marginBottom: 8 }}>
                {filteredCustom.map((v) => (
                  <div
                    key={v.voice_id}
                    style={{
                      display: 'flex',
                      justifyContent: 'space-between',
                      alignItems: 'center',
                      padding: '4px 6px',
                      borderRadius: 4,
                      background: v.voice_id === currentVoiceId ? 'var(--accent-bg, #2a3a4a)' : 'transparent',
                      marginBottom: 2,
                    }}
                  >
                    <div style={{ fontSize: 12 }}>{v.name || v.voice_id}</div>
                    <button
                      className="small"
                      onClick={() => selectVoice(v)}
                      disabled={v.voice_id === currentVoiceId}
                    >
                      {v.voice_id === currentVoiceId ? '✓' : '选'}
                    </button>
                  </div>
                ))}
                {filteredCustom.length === 0 && <div className="muted small">暂无自定义音色</div>}
              </div>

              {/* 克隆表单 */}
              <div style={{ borderTop: '1px solid var(--border, #333)', paddingTop: 8 }}>
                <div style={{ fontSize: 11, fontWeight: 600, marginBottom: 4 }}>上传音频克隆音色</div>
                <input
                  type="text"
                  placeholder="音色名称"
                  value={cloneName}
                  onChange={(e) => setCloneName(e.target.value)}
                  style={{ width: '100%', marginBottom: 4, padding: '3px 6px', fontSize: 11 }}
                />
                <input
                  type="file"
                  accept="audio/*"
                  onChange={(e) => setCloneFile(e.target.files?.[0] || null)}
                  style={{ width: '100%', marginBottom: 4, fontSize: 11 }}
                />
                <textarea
                  placeholder="参考音频中说的文字（可选）"
                  value={cloneText}
                  onChange={(e) => setCloneText(e.target.value)}
                  style={{ width: '100%', marginBottom: 4, padding: '3px 6px', fontSize: 11, height: 40, resize: 'vertical' }}
                />
                <button
                  className="small"
                  onClick={doClone}
                  disabled={cloning || !cloneName.trim() || !cloneFile}
                  style={{ width: '100%' }}
                >
                  {cloning ? '克隆中...' : '开始克隆'}
                </button>
              </div>
            </div>
          )}

          {/* 试听播放器 */}
          {previewUrl && (
            <audio
              ref={audioRef}
              src={previewUrl}
              controls
              style={{ width: '100%', marginTop: 8 }}
            />
          )}
        </div>
      )}
    </div>
  );
}
