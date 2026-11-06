import { useEffect, useRef, useState } from 'react';
import axios from 'axios';
import {
  ArrowLeft,
  Check,
  ChevronRight,
  Download,
  File,
  Folder,
  FolderPlus,
  Loader2,
  Pencil,
  RefreshCw,
  Search,
  Trash2,
  Upload,
  X,
} from 'lucide-react';
import { projectFilesApi as api, errorMessage } from '../../api/client';
import type { Entry, Listing, ProjectListing } from '../../api/types';
import DirectoryBranch from './DirectoryBranch';
import '../../project-files.css';

type Dialog = { kind: 'delete' | 'rename' | 'replace'; entry: Entry } | { kind: 'folder' };
const failure = (error: unknown) => errorMessage(error, '操作失败，请重试');
const bytes = (value: number) =>
  value < 1024
    ? `${value} B`
    : value < 1048576
      ? `${(value / 1024).toFixed(1)} KB`
      : `${(value / 1048576).toFixed(1)} MB`;

export default function ProjectFiles({
  projectId,
  projectNames,
  refreshToken,
  disabled,
  onScanPath,
  onBusyChange,
  onProjectSelect,
  onProjectsListed,
}: {
  projectId: string;
  projectNames: string[];
  refreshToken?: string;
  disabled: boolean;
  onScanPath: (path: string) => void;
  onBusyChange: (busy: boolean) => void;
  onProjectSelect: (projectId: string) => void;
  onProjectsListed?: (names: string[]) => void;
}) {
  const base = `/projects/${encodeURIComponent(projectId)}/files`;
  const [prefix, setPrefix] = useState('');
  // Keep the initial browser location aligned with the selected project.
  const [atStorageRoot, setAtStorageRoot] = useState(!projectId);
  const [search, setSearch] = useState('');
  const [items, setItems] = useState<Entry[]>([]);
  const projectQuery = search.trim().toLocaleLowerCase();
  const visibleItems =
    atStorageRoot && projectQuery
      ? items.filter((item) => item.name.toLocaleLowerCase().includes(projectQuery))
      : items;
  const fileSearch = atStorageRoot ? '' : search;
  const searchLabel = atStorageRoot ? '搜索项目名称' : '搜索当前目录及子目录';
  const [next, setNext] = useState<string | null>(null);
  const [backend, setBackend] = useState('');
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [name, setName] = useState('');
  const [replacement, setReplacement] = useState<globalThis.File | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const folderInput = useRef<HTMLInputElement>(null);
  const [uploadProgress, setUploadProgress] = useState('');
  const modal = useRef<HTMLFormElement>(null);
  const requestId = useRef(0);
  const previousProject = useRef(projectId);
  useEffect(() => {
    if (previousProject.current !== projectId) {
      if (projectId) setAtStorageRoot(false);
      else setAtStorageRoot(true);
      setPrefix('');
      setSearch('');
      setNotice('');
      previousProject.current = projectId;
    }
  }, [projectId]);
  const locked = busy || disabled || loading;

  useEffect(() => {
    onBusyChange(busy);
    return () => onBusyChange(false);
  }, [busy, onBusyChange]);

  useEffect(() => {
    if (!dialog) return;
    const previous = document.activeElement as HTMLElement | null;
    return () => previous?.focus();
  }, [dialog]);

  useEffect(() => {
    const id = ++requestId.current;
    const controller = new AbortController();
    setLoading(true);
    setItems([]);
    setNext(null);
    setError('');
    const timer = setTimeout(() => {
      if (!atStorageRoot && !projectId) {
        setLoading(false);
        return;
      }
      const request = atStorageRoot
        ? api.get<ProjectListing>('/storage/projects', { signal: controller.signal })
        : api.get<Listing>(base, {
            params: { prefix, search: fileSearch },
            signal: controller.signal,
          });
      request
        .then(({ data }) => {
          if (id !== requestId.current) return;
          setItems(data.items);
          setNext('next_cursor' in data ? data.next_cursor : null);
          setBackend(data.storage_backend);
          if (atStorageRoot) onProjectsListed?.(data.items.map((item) => item.name));
        })
        .catch((e) => {
          if (!axios.isCancel(e) && id === requestId.current) setError(failure(e));
        })
        .finally(() => {
          if (id === requestId.current) setLoading(false);
        });
    }, 250);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [
    atStorageRoot,
    base,
    projectId,
    prefix,
    fileSearch,
    revision,
    refreshToken,
    onProjectsListed,
  ]);

  const more = async () => {
    const id = requestId.current;
    setLoading(true);
    try {
      const { data } = await api.get<Listing>(base, { params: { prefix, search, cursor: next } });
      if (id === requestId.current) {
        setItems((previous) => [...previous, ...data.items]);
        setNext(data.next_cursor);
      }
    } catch (e) {
      if (id === requestId.current) setError(failure(e));
    } finally {
      if (id === requestId.current) setLoading(false);
    }
  };
  const navigate = (path: string) => {
    setAtStorageRoot(false);
    setPrefix(path);
    setSearch('');
    setNotice('');
  };
  const goStorageRoot = () => {
    setAtStorageRoot(true);
    setPrefix('');
    setSearch('');
    setNotice('');
    setError('');
  };
  const selectProject = (name: string) => {
    setAtStorageRoot(false);
    setPrefix('');
    setSearch('');
    onProjectSelect(name);
  };
  const goParent = () => {
    if (atStorageRoot) return;
    if (prefix) navigate(prefix.split('/').slice(0, -1).join('/'));
    else goStorageRoot();
  };
  const open = (value: Dialog) => {
    setDialog(value);
    setName(value.kind === 'rename' ? value.entry.name : '');
    setReplacement(null);
    setError('');
  };
  const upload = async (files: FileList | null, folder = false) => {
    if (!files?.length) return;
    const selected = Array.from(files);
    if (selected.some((file) => file.size > 100 * 1024 * 1024)) {
      setError('单个文件不能超过 100 MB');
      if (input.current) input.current.value = '';
      if (folderInput.current) folderInput.current.value = '';
      return;
    }
    const storageRoot = atStorageRoot;
    if (storageRoot && !folder) return;
    const batches: globalThis.File[][] = [];
    let batch: globalThis.File[] = [],
      totalBytes = 0;
    for (const file of selected) {
      if (batch.length && (batch.length >= 50 || totalBytes + file.size > 100 * 1024 * 1024)) {
        batches.push(batch);
        batch = [];
        totalBytes = 0;
      }
      batch.push(file);
      totalBytes += file.size;
    }
    if (batch.length) batches.push(batch);
    let uploaded = 0,
      failed = 0,
      completed = 0;
    const errors: string[] = [];
    setBusy(true);
    setError('');
    setNotice('');
    try {
      for (const group of batches) {
        const form = new FormData();
        group.forEach((file) => {
          form.append('files', file);
          if (folder) form.append('paths', file.webkitRelativePath || file.name);
        });
        try {
          const { data } = await api.post(storageRoot ? '/storage/folders/upload' : base, form, {
            params: storageRoot ? undefined : { prefix },
            onUploadProgress: (event) => {
              const percent = event.total ? Math.round((event.loaded / event.total) * 100) : 0;
              setUploadProgress(
                `已处理 ${completed}/${selected.length} 个文件，当前批次 ${percent}%`,
              );
            },
          });
          uploaded += data.uploaded;
          failed += data.failed;
          errors.push(
            ...data.results
              .filter((row: { success: boolean }) => !row.success)
              .map((row: { name: string; error: string }) => `${row.name}：${row.error}`),
          );
        } catch (e) {
          failed += group.length;
          errors.push(
            `${group[0].webkitRelativePath || group[0].name} 等 ${group.length} 个文件：${failure(e)}`,
          );
        }
        completed += group.length;
        setUploadProgress(`已处理 ${completed}/${selected.length} 个文件`);
      }
      setNotice(`上传成功 ${uploaded} 个，失败 ${failed} 个`);
      const listing = storageRoot
        ? await api.get<ProjectListing>('/storage/projects')
        : await api.get<Listing>(base, { params: { prefix, search } });
      setItems(listing.data.items);
      if (storageRoot) onProjectsListed?.(listing.data.items.map((item) => item.name));
      setNext('next_cursor' in listing.data ? listing.data.next_cursor : null);
    } catch (e) {
      errors.push(failure(e));
    } finally {
      setError(errors.join('\n'));
      setBusy(false);
      setUploadProgress('');
      if (input.current) input.current.value = '';
      if (folderInput.current) folderInput.current.value = '';
    }
  };
  const confirm = async () => {
    if (!dialog) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      if (dialog.kind === 'folder') {
        await api.post(atStorageRoot ? '/storage/projects' : `${base}/folders`, {
          path: atStorageRoot ? name.trim() : prefix ? `${prefix}/${name.trim()}` : name.trim(),
        });
      } else {
        const params = { path: dialog.entry.path, etag: dialog.entry.etag };
        if (dialog.kind === 'delete') {
          if (dialog.entry.is_dir) {
            await api.delete(
              atStorageRoot
                ? `/storage/projects/${encodeURIComponent(dialog.entry.name)}`
                : `${base}/folders`,
              {
                data: { path: dialog.entry.path, confirmation: name },
              },
            );
            if (atStorageRoot && projectId === dialog.entry.name) onProjectSelect('');
          } else await api.delete(base, { params });
        }
        if (dialog.kind === 'rename') await api.patch(base, { ...params, new_name: name.trim() });
        if (dialog.kind === 'replace' && replacement) {
          const form = new FormData();
          form.append('file', replacement);
          await api.put(base, form, { params });
        }
      }
      setNotice(
        dialog.kind === 'delete'
          ? '已删除'
          : dialog.kind === 'replace'
            ? '文件已替换，已有汇总结果未变更'
            : '已保存',
      );
      setDialog(null);
      setRevision((value) => value + 1);
    } catch (e) {
      setError(failure(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="project-files" aria-label="项目文件仓库">
      <div className="pf-heading">
        <Folder size={16} className="pf-heading-icon" />
        <h3>项目文件仓库</h3>
        <span className="pf-backend">
          {backend === 'minio' ? '对象存储' : backend === 'local' ? '本地存储' : ''}
        </span>
        <button
          type="button"
          className="pf-command"
          disabled={locked || !projectId || atStorageRoot}
          onClick={() => input.current?.click()}
        >
          <Upload size={16} />
          上传文件
        </button>
        <button
          type="button"
          className="pf-command"
          disabled={locked || (!atStorageRoot && !projectId)}
          onClick={() => folderInput.current?.click()}
        >
          <FolderPlus size={16} />
          上传文件夹
        </button>
        <button
          type="button"
          className="pf-command"
          title="新建文件夹"
          aria-label="新建文件夹"
          disabled={locked || (!atStorageRoot && !projectId)}
          onClick={() => open({ kind: 'folder' })}
        >
          <FolderPlus size={16} />
          新建文件夹
        </button>
        <button
          type="button"
          className="pf-icon"
          title="刷新"
          aria-label="刷新"
          disabled={locked || loading}
          onClick={() => {
            setNotice('');
            setRevision((value) => value + 1);
          }}
        >
          <RefreshCw size={17} />
        </button>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          onChange={(e) => void upload(e.target.files)}
        />
        <input
          ref={folderInput}
          type="file"
          multiple
          hidden
          {...{ webkitdirectory: '', directory: '' }}
          onChange={(e) => void upload(e.target.files, true)}
        />
      </div>
      <div className="pf-browser">
        <aside className="pf-tree" aria-label="项目目录">
          <div className="pf-tree-heading">项目目录</div>
          <button
            type="button"
            className={`pf-tree-all ${atStorageRoot ? 'is-selected' : ''}`}
            disabled={locked}
            onClick={goStorageRoot}
          >
            <Folder size={15} />
            全部项目
          </button>
          <div className="pf-tree-projects">
            {projectNames.map((name) =>
              name === projectId ? (
                <DirectoryBranch
                  key={name}
                  projectId={name}
                  path=""
                  label={name}
                  activePath={prefix}
                  selected={!atStorageRoot}
                  disabled={locked}
                  revision={`${revision}:${refreshToken || ''}`}
                  onNavigate={navigate}
                />
              ) : (
                <button
                  type="button"
                  className="pf-tree-project"
                  key={name}
                  title={name}
                  disabled={locked}
                  onClick={() => selectProject(name)}
                >
                  <ChevronRight size={12} />
                  <Folder size={15} />
                  <span>{name}</span>
                </button>
              ),
            )}
          </div>
        </aside>
        <div className="pf-content">
          <div className="pf-navigation">
            <button
              className="pf-command pf-parent"
              title={
                atStorageRoot
                  ? '已在 pid-projects 根目录'
                  : prefix
                    ? '返回上一级文件夹'
                    : '返回 pid-projects'
              }
              aria-label={
                atStorageRoot
                  ? '已在 pid-projects 根目录'
                  : prefix
                    ? '返回上一级文件夹'
                    : '返回 pid-projects'
              }
              disabled={atStorageRoot || locked}
              onClick={goParent}
            >
              <ArrowLeft size={17} />
              {atStorageRoot ? 'pid-projects 根目录' : prefix ? '返回上一级' : '返回 pid-projects'}
            </button>
            <nav aria-label="文件路径">
              {atStorageRoot ? (
                <button className="pf-root-link" disabled={locked}>
                  pid-projects
                </button>
              ) : (
                <>
                  <button className="pf-root-link" disabled={locked} onClick={() => navigate('')}>
                    {projectId || '未选择项目'}
                  </button>
                  {prefix
                    .split('/')
                    .filter(Boolean)
                    .map((part, index, parts) => (
                      <span key={index}>
                        {' / '}
                        <button
                          disabled={locked}
                          onClick={() => navigate(parts.slice(0, index + 1).join('/'))}
                        >
                          {part}
                        </button>
                      </span>
                    ))}
                </>
              )}
            </nav>
            {!atStorageRoot && !prefix && <span className="pf-root-state">项目根目录</span>}
            {atStorageRoot ? (
              <span className="pf-root-state">全部项目</span>
            ) : (
              <button
                className="pf-command"
                disabled={locked || !projectId}
                onClick={() => {
                  onScanPath(prefix);
                  setNotice('扫描目录已设置');
                }}
              >
                <Check size={16} />
                设为扫描目录
              </button>
            )}
          </div>
          <label className="pf-search">
            <Search size={16} />
            <input
              aria-label={searchLabel}
              placeholder={searchLabel}
              disabled={busy || disabled}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </label>
          {notice && (
            <div role="status" className="pf-notice">
              {notice}
            </div>
          )}
          {error && !dialog && (
            <div role="alert" className="pf-error">
              {error}
            </div>
          )}
          {busy && (
            <div role="status" className="pf-notice">
              <Loader2 size={16} className="animate-spin" />
              {uploadProgress || '处理中...'}
            </div>
          )}
          <div className="pf-table-scroll">
            <table>
              <thead>
                <tr>
                  <th>名称</th>
                  <th>大小</th>
                  <th>修改时间</th>
                  <th>操作</th>
                </tr>
              </thead>
              <tbody>
                {visibleItems.map((item) => (
                  <tr key={item.path}>
                    <td>
                      {item.is_dir ? (
                        <button
                          className="pf-file-name pf-folder-entry"
                          title={atStorageRoot ? `进入项目 ${item.name}` : `进入 ${item.name}`}
                          aria-label={atStorageRoot ? `进入项目 ${item.name}` : `进入 ${item.name}`}
                          disabled={locked}
                          onClick={() =>
                            atStorageRoot ? selectProject(item.name) : navigate(item.path)
                          }
                        >
                          <Folder size={18} className="pf-folder" />
                          <span>{item.name}</span>
                          <span className="pf-enter">进入</span>
                        </button>
                      ) : (
                        <span className="pf-file-name">
                          <File size={17} />
                          <span>{item.name}</span>
                        </span>
                      )}
                    </td>
                    <td>{item.is_dir ? '-' : bytes(item.size)}</td>
                    <td>
                      {item.modified
                        ? new Date(item.modified).toLocaleString('zh-CN', { hour12: false })
                        : '-'}
                    </td>
                    <td>
                      <div className="pf-actions">
                        {!item.is_dir && (
                          <>
                            <a
                              className="pf-icon"
                              title="下载"
                              aria-label={`下载 ${item.name}`}
                              href={`/api${base}/download?${new URLSearchParams({ path: item.path })}`}
                              download
                            >
                              <Download size={16} />
                            </a>
                            <button
                              className="pf-icon"
                              title="重命名"
                              aria-label={`重命名 ${item.name}`}
                              disabled={locked}
                              onClick={() => open({ kind: 'rename', entry: item })}
                            >
                              <Pencil size={16} />
                            </button>
                            <button
                              className="pf-icon"
                              title="替换文件"
                              aria-label={`替换 ${item.name}`}
                              disabled={locked}
                              onClick={() => open({ kind: 'replace', entry: item })}
                            >
                              <Upload size={16} />
                            </button>
                          </>
                        )}
                        <button
                          className="pf-icon pf-danger"
                          title={item.is_dir ? '删除文件夹' : '删除文件'}
                          aria-label={`删除 ${item.name}`}
                          disabled={locked}
                          onClick={() => open({ kind: 'delete', entry: item })}
                        >
                          <Trash2 size={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {!visibleItems.length && (
            <div className="pf-empty">
              {loading
                ? '正在读取文件...'
                : error
                  ? '读取失败'
                  : atStorageRoot
                    ? projectQuery
                      ? '没有匹配项目'
                      : 'pid-projects 下暂无项目'
                    : search
                      ? '没有匹配文件'
                      : '当前目录为空'}
            </div>
          )}
          {next && (
            <button
              className="pf-command pf-more"
              disabled={loading || locked}
              onClick={() => void more()}
            >
              {loading ? '加载中...' : '加载更多'}
            </button>
          )}
          <div className="pf-list-footer">
            <span>
              {loading
                ? '正在读取…'
                : `当前显示 ${visibleItems.length} 项${next ? '，可加载更多' : ''}`}
            </span>
            <span>{atStorageRoot ? '全部项目' : '浏览目录'}</span>
          </div>
        </div>
      </div>
      {dialog && (
        <div
          className="pf-modal-backdrop"
          onKeyDown={(e) => {
            if (e.key === 'Escape' && !busy) setDialog(null);
            if (e.key === 'Tab') {
              const controls = modal.current?.querySelectorAll<HTMLElement>(
                'button:not(:disabled), input:not(:disabled)',
              );
              if (!controls?.length) {
                e.preventDefault();
                return;
              }
              const first = controls[0],
                last = controls[controls.length - 1];
              if (e.shiftKey && document.activeElement === first) {
                e.preventDefault();
                last.focus();
              }
              if (!e.shiftKey && document.activeElement === last) {
                e.preventDefault();
                first.focus();
              }
            }
          }}
        >
          <form
            ref={modal}
            className="pf-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="pf-dialog-title"
            onSubmit={(e) => {
              e.preventDefault();
              void confirm();
            }}
          >
            <div className="pf-heading">
              <h3 id="pf-dialog-title">
                {
                  {
                    folder: '新建文件夹',
                    rename: '重命名',
                    replace: '替换文件',
                    delete:
                      'entry' in dialog && dialog.entry.is_dir
                        ? atStorageRoot
                          ? '删除项目文件夹'
                          : '删除文件夹'
                        : '删除文件',
                  }[dialog.kind]
                }
              </h3>
              <button
                type="button"
                className="pf-icon"
                aria-label="关闭"
                disabled={busy}
                onClick={() => setDialog(null)}
              >
                <X size={18} />
              </button>
            </div>
            {'entry' in dialog && (
              <p className="pf-target">
                {atStorageRoot ? dialog.entry.path : `${projectId}/${dialog.entry.path}`}
              </p>
            )}
            {dialog.kind === 'delete' &&
              (dialog.entry.is_dir ? (
                <>
                  <p>
                    将删除此文件夹及其全部子文件夹和文件，包括其中的 JSON
                    和汇总文件。此操作不可撤销。
                  </p>
                  <label>
                    请输入文件夹名称“{dialog.entry.name}”确认删除
                    <input
                      autoFocus
                      required
                      aria-label="确认文件夹名称"
                      value={name}
                      onChange={(e) => setName(e.target.value)}
                      disabled={busy}
                    />
                  </label>
                </>
              ) : (
                <p>确认删除此文件？此操作不可撤销，已有 JSON 和汇总文件不会随之删除。</p>
              ))}
            {(dialog.kind === 'folder' || dialog.kind === 'rename') && (
              <label>
                名称
                <input
                  autoFocus
                  required
                  aria-label="名称"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  disabled={busy}
                />
              </label>
            )}
            {dialog.kind === 'replace' && (
              <>
                <p>确认覆盖原文件？已有 JSON 和汇总文件不会自动更新。</p>
                <input
                  autoFocus
                  type="file"
                  required
                  aria-label="替换文件"
                  accept={
                    dialog.entry.name.includes('.')
                      ? `.${dialog.entry.name.split('.').pop()}`
                      : undefined
                  }
                  onChange={(e) => setReplacement(e.target.files?.[0] ?? null)}
                  disabled={busy}
                />
              </>
            )}
            {error && (
              <div role="alert" className="pf-error">
                {error}
              </div>
            )}
            <div className="pf-dialog-actions">
              <button
                autoFocus={dialog.kind === 'delete' && !dialog.entry.is_dir}
                type="button"
                className="pf-command"
                disabled={busy}
                onClick={() => setDialog(null)}
              >
                取消
              </button>
              <button
                type="submit"
                className={`pf-command ${dialog.kind === 'delete' ? 'pf-delete-confirm' : 'pf-primary'}`}
                disabled={
                  busy ||
                  (dialog.kind === 'delete' && dialog.entry.is_dir && name !== dialog.entry.name) ||
                  (dialog.kind === 'replace' && !replacement) ||
                  ((dialog.kind === 'folder' || dialog.kind === 'rename') && !name.trim())
                }
              >
                {busy
                  ? '处理中...'
                  : dialog.kind === 'delete'
                    ? '确认删除'
                    : dialog.kind === 'replace'
                      ? '确认替换'
                      : '保存'}
              </button>
            </div>
          </form>
        </div>
      )}
    </section>
  );
}
