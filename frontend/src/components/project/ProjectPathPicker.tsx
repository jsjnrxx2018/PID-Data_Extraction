import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { ArrowLeft, Check, ChevronDown, ChevronRight, Folder } from 'lucide-react';
import { api } from '../../api/client';
import type { ProjectPathEntry } from '../../api/types';

export default function ProjectPathPicker({
  projectId,
  value,
  onChange,
  disabled,
}: {
  projectId: string;
  value: string;
  onChange: (value: string) => void;
  disabled: boolean;
}) {
  const pickerRef = useRef<HTMLDivElement>(null);
  const [open, setOpen] = useState(false);
  const [prefix, setPrefix] = useState('');
  const [items, setItems] = useState<ProjectPathEntry[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    setOpen(false);
    setPrefix('');
  }, [projectId]);

  useEffect(() => {
    if (!open) return;
    const close = (event: MouseEvent) => {
      if (!pickerRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  useEffect(() => {
    if (!open || !projectId.trim()) {
      setItems([]);
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError('');
    api
      .get<{ items: ProjectPathEntry[] }>(
        `/projects/${encodeURIComponent(projectId.trim())}/files`,
        {
          params: { prefix },
          signal: controller.signal,
        },
      )
      .then(({ data }) => {
        setItems((data.items ?? []).filter((item) => item.is_dir));
      })
      .catch((errorValue) => {
        if (!axios.isCancel(errorValue)) setError('目录读取失败，请重试');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [open, prefix, projectId]);

  const normalize = (path: string) => path.replace(/^\/+|\/+$/g, '');
  const openPicker = () => {
    setPrefix(normalize(value.trim()));
    setOpen(true);
  };
  const choose = (path: string, close = false) => {
    const normalized = normalize(path);
    setPrefix(normalized);
    onChange(normalized);
    if (close) setOpen(false);
  };
  const goParent = () => choose(prefix.split('/').slice(0, -1).join('/'));

  return (
    <div ref={pickerRef} className="project-path-picker">
      <div className="project-path-control">
        <input
          id="project-path"
          value={value}
          disabled={disabled}
          placeholder="例如：Data Sheet/阀门"
          aria-label="扫描目录"
          onFocus={openPicker}
          onChange={(event) => onChange(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === 'Escape') setOpen(false);
          }}
        />
        <button
          type="button"
          className={`project-path-trigger${open ? ' is-open' : ''}`}
          aria-label="选择扫描目录"
          aria-expanded={open}
          disabled={disabled || !projectId.trim()}
          onMouseDown={(event) => event.preventDefault()}
          onClick={openPicker}
        >
          <ChevronDown size={17} />
        </button>
      </div>
      {open && (
        <div className="project-path-menu" role="dialog" aria-label="选择扫描目录">
          <div className="project-path-menu-head">
            <div className="min-w-0">
              <span>当前目录</span>
              <strong title={prefix || `${projectId.trim()} / 项目根目录`}>
                {prefix || `${projectId.trim()} / 项目根目录`}
              </strong>
            </div>
            <button
              type="button"
              className="project-path-up"
              disabled={!prefix || loading}
              onClick={goParent}
            >
              <ArrowLeft size={14} />
              上一级
            </button>
          </div>
          <button
            type="button"
            className="project-path-select"
            disabled={loading}
            onClick={() => choose(prefix, true)}
          >
            <Check size={15} />
            <span>选择此目录</span>
            <small>{prefix || '项目根目录'}</small>
          </button>
          {loading && <div className="project-path-state">正在读取目录...</div>}
          {error && <div className="project-path-state is-error">{error}</div>}
          {!loading && !error && !projectId.trim() && (
            <div className="project-path-state">请先填写项目编号</div>
          )}
          {!loading && !error && projectId.trim() && !items.length && (
            <div className="project-path-state">当前目录没有子文件夹</div>
          )}
          {!loading && !error && items.length > 0 && (
            <div className="project-path-items">
              {items.map((item) => (
                <button
                  key={item.path}
                  type="button"
                  className="project-path-item"
                  onClick={() => choose(item.path)}
                >
                  <Folder size={16} />
                  <span>{item.name}</span>
                  <ChevronRight size={15} />
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
