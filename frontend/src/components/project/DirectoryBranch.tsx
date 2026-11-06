import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import { ChevronDown, ChevronRight, Folder, FolderOpen } from 'lucide-react';
import { projectFilesApi as api } from '../../api/client';
import type { Entry, Listing } from '../../api/types';

export default function DirectoryBranch({
  projectId,
  path,
  label,
  activePath,
  selected,
  disabled,
  revision,
  onNavigate,
}: {
  projectId: string;
  path: string;
  label: string;
  activePath: string;
  selected: boolean;
  disabled: boolean;
  revision: string;
  onNavigate: (path: string) => void;
}) {
  const [expanded, setExpanded] = useState(!path);
  const [folders, setFolders] = useState<Entry[]>([]);
  const [next, setNext] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const requestId = useRef(0);
  useEffect(() => {
    if (selected && (activePath === path || !path || activePath.startsWith(`${path}/`)))
      setExpanded(true);
  }, [activePath, path, selected]);
  useEffect(() => {
    if (!expanded) return;
    const id = ++requestId.current;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    setFolders([]);
    setNext(null);
    api
      .get<Listing>(`/projects/${encodeURIComponent(projectId)}/files`, {
        params: { prefix: path },
        signal: controller.signal,
      })
      .then(({ data }) => {
        if (id === requestId.current) {
          setFolders(data.items.filter((i) => i.is_dir));
          setNext(data.next_cursor);
        }
      })
      .catch((e) => {
        if (!axios.isCancel(e) && id === requestId.current) setError('目录读取失败');
      })
      .finally(() => {
        if (id === requestId.current && !controller.signal.aborted) setLoading(false);
      });
    return () => {
      controller.abort();
      ++requestId.current;
    };
  }, [expanded, path, projectId, revision]);
  const more = async () => {
    const id = requestId.current;
    setLoading(true);
    try {
      const { data } = await api.get<Listing>(`/projects/${encodeURIComponent(projectId)}/files`, {
        params: { prefix: path, cursor: next },
      });
      if (id === requestId.current) {
        setFolders((previous) => [...previous, ...data.items.filter((i) => i.is_dir)]);
        setNext(data.next_cursor);
        setError('');
      }
    } catch {
      if (id === requestId.current) setError('目录读取失败');
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  };
  return (
    <div className="pf-tree-branch">
      <div className={`pf-tree-row ${selected && path === activePath ? 'is-selected' : ''}`}>
        <button
          type="button"
          className="pf-tree-toggle"
          aria-label={`${expanded ? '收起' : '展开'} ${label}`}
          aria-expanded={expanded}
          disabled={disabled}
          onClick={() => setExpanded((value) => !value)}
        >
          {expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}
        </button>
        <button
          type="button"
          className="pf-tree-label"
          disabled={disabled}
          title={label}
          onClick={() => {
            setExpanded(true);
            onNavigate(path);
          }}
        >
          {expanded ? <FolderOpen size={15} /> : <Folder size={15} />}
          <span>{label}</span>
        </button>
      </div>
      {expanded && (
        <div className="pf-tree-children">
          {folders.map((item) => (
            <DirectoryBranch
              key={item.path}
              projectId={projectId}
              path={item.path}
              label={item.name}
              activePath={activePath}
              selected={selected}
              disabled={disabled}
              revision={revision}
              onNavigate={onNavigate}
            />
          ))}
          {loading && <span className="pf-tree-state">读取中…</span>}
          {error && (
            <button
              type="button"
              className="pf-tree-state is-error"
              onClick={() => {
                setExpanded(false);
              }}
            >
              目录读取失败，收起后重试
            </button>
          )}
          {next && (
            <button
              type="button"
              className="pf-tree-state"
              disabled={disabled || loading}
              onClick={() => void more()}
            >
              加载更多目录
            </button>
          )}
        </div>
      )}
    </div>
  );
}
