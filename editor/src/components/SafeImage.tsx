import { useState, type ImgHTMLAttributes } from 'react';

import { IconImage, IconRetry } from './icons';

function withRetryKey(url: string, key: number): string {
  if (!key) return url;
  const [base, hash] = url.split('#');
  const sep = base.includes('?') ? '&' : '?';
  return `${base}${sep}svretry=${key}${hash ? `#${hash}` : ''}`;
}

interface SafeImageProps extends ImgHTMLAttributes<HTMLImageElement> {
  src?: string;
}

/** 图片加载失败时展示占位与重试按钮，避免节点里出现破图 */
export function SafeImage({ src, alt, className, ...rest }: SafeImageProps) {
  const [failed, setFailed] = useState(false);
  const [retryKey, setRetryKey] = useState(0);

  if (!src) return null;
  if (failed) {
    return (
      <span className={`img-fallback ${className ?? ''}`} title="图片加载失败">
        <IconImage size={18} />
        <button
          type="button"
          className="img-retry nodrag"
          title="重新加载图片"
          onClick={(event) => {
            event.stopPropagation();
            setFailed(false);
            setRetryKey((key) => key + 1);
          }}
        >
          <IconRetry size={11} />
          重试
        </button>
      </span>
    );
  }
  return (
    <img
      {...rest}
      src={withRetryKey(src, retryKey)}
      alt={alt ?? ''}
      className={className}
      onError={() => setFailed(true)}
    />
  );
}
