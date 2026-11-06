import { useState, type ReactNode, type RefObject } from 'react';
import { FileArchive, FileSpreadsheet, RotateCcw, UploadCloud, X } from 'lucide-react';
import { Panel } from './Workspace';

function EmptyState({
  icon = <FileSpreadsheet size={32} />,
  title,
  description,
}: {
  icon?: ReactNode;
  title: string;
  description: string;
}) {
  return (
    <div className="empty-state">
      {icon}
      <strong>{title}</strong>
      <p>{description}</p>
    </div>
  );
}

function formatBytes(bytes: number) {
  return bytes < 1024
    ? `${bytes} B`
    : bytes < 1048576
      ? `${(bytes / 1024).toFixed(1)} KB`
      : `${(bytes / 1048576).toFixed(2)} MB`;
}

function LocalFileTable({
  files,
  busy,
  completed,
  onRemove,
  zip = false,
}: {
  files: File[];
  busy: boolean;
  completed: boolean;
  onRemove?: () => void;
  zip?: boolean;
}) {
  return (
    <div className="work-table-scroll">
      <table className="work-table source-table">
        <thead>
          <tr>
            <th>文件名</th>
            <th className="file-type-column">类型</th>
            <th>大小</th>
            <th>状态</th>
            {onRemove && <th className="remove-column">操作</th>}
          </tr>
        </thead>
        <tbody>
          {files.map((file, i) => (
            <tr key={`${file.name}-${i}`}>
              <td>
                <span className="source-name">
                  {zip ? <FileArchive size={17} /> : <FileSpreadsheet size={17} />}
                  <span title={file.name}>{file.name}</span>
                </span>
              </td>
              <td className="file-type-column">{file.name.split('.').pop()?.toUpperCase()}</td>
              <td className="nowrap">{formatBytes(file.size)}</td>
              <td className="nowrap">
                <span className="file-status">
                  {busy ? '处理中' : completed ? '已处理' : '待处理'}
                </span>
              </td>
              {onRemove && (
                <td>
                  <button
                    type="button"
                    className="icon-button"
                    title="移除文件"
                    aria-label="移除文件"
                    disabled={busy}
                    onClick={onRemove}
                  >
                    <X size={15} />
                  </button>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function FileSource({
  files,
  fileRef,
  onFiles,
  onClear,
  busy,
  completed,
  zip = false,
  multiple = false,
}: {
  files: File[];
  fileRef: RefObject<HTMLInputElement>;
  onFiles: (files: FileList | null) => void;
  onClear: () => void;
  busy: boolean;
  completed: boolean;
  zip?: boolean;
  multiple?: boolean;
}) {
  const [dragging, setDragging] = useState(false);
  const choose = zip ? '选择 ZIP 文件' : multiple ? '选择多个 Excel' : '选择 Excel';
  return (
    <Panel
      title={zip ? 'ZIP 源文件' : '源文件'}
      icon={zip ? <FileArchive size={15} /> : <FileSpreadsheet size={15} />}
      meta={files.length ? `${files.length} 个文件` : '未选择文件'}
      className="source-panel"
    >
      <div className="work-toolbar">
        <button
          type="button"
          className="work-button"
          disabled={busy}
          onClick={() => fileRef.current?.click()}
        >
          <UploadCloud size={16} />
          {choose}
        </button>
        <span className="toolbar-divider" />
        <button
          type="button"
          className="work-button quiet"
          disabled={busy || !files.length}
          onClick={onClear}
        >
          <RotateCcw size={15} />
          清空已选文件
        </button>
        <span className="toolbar-hint">
          {zip ? '.zip · 最大 200 MB' : '.xls / .xlsx / .xlsm · 单文件最大 50 MB'}
        </span>
      </div>
      <input
        ref={fileRef}
        type="file"
        hidden
        disabled={busy}
        accept={zip ? '.zip' : '.xls,.xlsx,.xlsm'}
        multiple={multiple}
        onChange={(e) => {
          onFiles(e.target.files);
          e.target.value = '';
        }}
      />
      <div
        className={`source-drop-area ${dragging ? 'is-dragging' : ''} ${files.length ? 'has-files' : ''}`}
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy) setDragging(true);
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false);
        }}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          if (!busy && e.dataTransfer.files.length) onFiles(e.dataTransfer.files);
        }}
      >
        {files.length ? (
          <LocalFileTable
            files={files}
            busy={busy}
            completed={completed}
            zip={zip}
            onRemove={multiple ? undefined : onClear}
          />
        ) : (
          <EmptyState
            icon={zip ? <FileArchive size={34} /> : <FileSpreadsheet size={34} />}
            title={
              zip
                ? '拖入 ZIP 压缩包'
                : multiple
                  ? '拖入需要汇总的 Excel 文件'
                  : '拖入一个 Excel 文件'
            }
            description={`或使用上方“${choose}”按钮添加文件`}
          />
        )}
      </div>
      <div className="panel-footnote">
        <span>
          {files.length
            ? `已选择 ${files.length} 个文件 · ${formatBytes(files.reduce((sum, f) => sum + f.size, 0))}`
            : '文件仅在开始处理后上传'}
          <span className="footnote-dot" />
          支持拖放添加{multiple ? '（替换当前选择）' : ''}
        </span>
        <span>本地规则解析</span>
      </div>
    </Panel>
  );
}
