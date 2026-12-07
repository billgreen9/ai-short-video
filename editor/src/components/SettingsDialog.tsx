import { useEffect, useState, type ReactNode } from 'react';

import { IMAGE_DEFAULT_SIZE, IMAGE_RATIOS, IMAGE_SIZES, formatImageSize } from '../lib/imageSizes';
import {
  DEFAULT_LLM_MODEL,
  IMAGE_MODEL_OPTIONS,
  VIDEO_ENGINE_OPTIONS,
  VIDEO_RATIOS,
  VIDEO_RESOLUTIONS,
  useSettingsStore,
} from '../store/settingsStore';
import { IconX } from './icons';

interface DialogProps {
  onClose: () => void;
}

interface SettingsShellProps extends DialogProps {
  title: string;
  sub: string;
  onReset: () => void;
  children: ReactNode;
}

/** 三个设置入口共用的弹窗外壳；配置项各自独立，互不影响 */
function SettingsShell({ title, sub, onReset, onClose, children }: SettingsShellProps) {
  return (
    <div className="modal-mask" onClick={onClose}>
      <div className="modal settings-modal" onClick={(event) => event.stopPropagation()}>
        <button className="settings-close" title="关闭" onClick={onClose}>
          <IconX size={15} />
        </button>
        <h3>{title}</h3>
        <p className="modal-sub">{sub}</p>
        {children}
        <div className="modal-actions settings-actions">
          <button onClick={onReset}>恢复默认</button>
          <button className="primary" onClick={onClose}>
            完成
          </button>
        </div>
      </div>
    </div>
  );
}

/** 图片默认：模型 / 比例 / 尺寸 */
export function ImageSettingsDialog({ onClose }: DialogProps) {
  const settings = useSettingsStore();
  const setSetting = useSettingsStore((state) => state.setSetting);
  const reset = useSettingsStore((state) => state.reset);

  const imageSizes = IMAGE_SIZES[settings.imageRatio] ?? [];
  const imageSize = imageSizes.includes(settings.imageSize)
    ? settings.imageSize
    : IMAGE_DEFAULT_SIZE[settings.imageRatio] ?? imageSizes[0] ?? '';

  return (
    <SettingsShell
      title="图片默认设置"
      sub="只影响之后新建的图片节点，已有节点与视频设置不受影响。"
      onReset={() => reset('image')}
      onClose={onClose}
    >
      <div className="settings-section">
        <div className="settings-section-title">图片生成</div>
        <label className="settings-row">
          <span>模型</span>
          <select
            value={settings.imageModel}
            onChange={(event) => setSetting('imageModel', event.target.value)}
          >
            {IMAGE_MODEL_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="settings-row">
          <span>画面比例</span>
          <select
            value={settings.imageRatio}
            onChange={(event) => setSetting('imageRatio', event.target.value)}
          >
            {IMAGE_RATIOS.map((ratio) => (
              <option key={ratio} value={ratio}>
                {ratio}
              </option>
            ))}
          </select>
        </label>
        <label className="settings-row">
          <span>尺寸</span>
          <select
            value={imageSize}
            onChange={(event) => setSetting('imageSize', event.target.value)}
          >
            {imageSizes.map((size) => (
              <option key={size} value={size}>
                {formatImageSize(size)}
                {size === IMAGE_DEFAULT_SIZE[settings.imageRatio] ? '（默认）' : ''}
              </option>
            ))}
          </select>
        </label>
      </div>
    </SettingsShell>
  );
}

/** 视频默认：引擎 / 比例 / 分辨率 / 时长 */
export function VideoSettingsDialog({ onClose }: DialogProps) {
  const settings = useSettingsStore();
  const setSetting = useSettingsStore((state) => state.setSetting);
  const reset = useSettingsStore((state) => state.reset);

  const videoResolutions = VIDEO_RESOLUTIONS[settings.videoEngine] ?? VIDEO_RESOLUTIONS.ffmpeg;

  return (
    <SettingsShell
      title="视频默认设置"
      sub="只影响之后新建的视频节点，已有节点与图片设置不受影响。"
      onReset={() => reset('video')}
      onClose={onClose}
    >
      <div className="settings-section">
        <div className="settings-section-title">视频生成</div>
        <label className="settings-row">
          <span>引擎</span>
          <select
            value={settings.videoEngine}
            onChange={(event) => setSetting('videoEngine', event.target.value)}
          >
            {VIDEO_ENGINE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <div className="settings-row settings-row-duo">
          <label>
            <span>比例</span>
            <select
              value={settings.videoRatio}
              onChange={(event) => setSetting('videoRatio', event.target.value)}
            >
              {VIDEO_RATIOS.map((ratio) => (
                <option key={ratio} value={ratio}>
                  {ratio}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>分辨率</span>
            <select
              value={settings.videoResolution}
              onChange={(event) => setSetting('videoResolution', event.target.value)}
            >
              {videoResolutions.map((resolution) => (
                <option key={resolution} value={resolution}>
                  {resolution}
                </option>
              ))}
            </select>
          </label>
          <label>
            <span>时长</span>
            <input
              type="number"
              min={1}
              max={30}
              value={settings.videoDuration}
              onChange={(event) => setSetting('videoDuration', Number(event.target.value))}
            />
          </label>
        </div>
      </div>
    </SettingsShell>
  );
}

/** 大模型：图片、视频各存一份提示词处理模型（火山方舟 ARK） */
export function LlmSettingsDialog({ onClose }: DialogProps) {
  const settings = useSettingsStore();
  const setSetting = useSettingsStore((state) => state.setSetting);
  const reset = useSettingsStore((state) => state.reset);
  const [imageModel, setImageModel] = useState(settings.imageLlmModel);
  const [videoModel, setVideoModel] = useState(settings.videoLlmModel);

  useEffect(() => {
    setImageModel(settings.imageLlmModel);
    setVideoModel(settings.videoLlmModel);
  }, [settings.imageLlmModel, settings.videoLlmModel]);

  const commit = () => {
    setSetting('imageLlmModel', imageModel);
    setSetting('videoLlmModel', videoModel);
  };

  return (
    <SettingsShell
      title="大模型设置"
      sub="图片、视频分别使用各自的大模型，互不影响；只对之后新建的节点生效。"
      onReset={() => {
        reset('llm');
        setImageModel(DEFAULT_LLM_MODEL);
        setVideoModel(DEFAULT_LLM_MODEL);
      }}
      onClose={() => {
        commit();
        onClose();
      }}
    >
      <div className="settings-section">
        <div className="settings-section-title">图片大模型</div>
        <div className="settings-row settings-row-static">
          <span>服务商</span>
          <span className="settings-static">火山方舟（ARK）</span>
        </div>
        <label className="settings-row">
          <span>模型</span>
          <input
            type="text"
            spellCheck={false}
            placeholder={DEFAULT_LLM_MODEL}
            value={imageModel}
            onChange={(event) => setImageModel(event.target.value)}
            onBlur={() => setSetting('imageLlmModel', imageModel)}
          />
        </label>
        <p className="settings-hint">
          用于 Flux 图片引擎的中文提示词翻译；其他图片模型直接使用原文，不经过大模型。
        </p>
      </div>

      <div className="settings-section">
        <div className="settings-section-title">视频大模型</div>
        <div className="settings-row settings-row-static">
          <span>服务商</span>
          <span className="settings-static">火山方舟（ARK）</span>
        </div>
        <label className="settings-row">
          <span>模型</span>
          <input
            type="text"
            spellCheck={false}
            placeholder={DEFAULT_LLM_MODEL}
            value={videoModel}
            onChange={(event) => setVideoModel(event.target.value)}
            onBlur={() => setSetting('videoLlmModel', videoModel)}
          />
        </label>
        <p className="settings-hint">
          用于 Flux 视频引擎的提示词翻译；火山 Seedance、MiniMax H3 与 ffmpeg 引擎不经过大模型。
        </p>
      </div>
    </SettingsShell>
  );
}
