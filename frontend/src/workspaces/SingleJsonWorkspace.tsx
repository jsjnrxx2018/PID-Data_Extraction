import type { RefObject } from 'react';
import { Database, FileJson, Loader2 } from 'lucide-react';
import type { SingleJsonExport } from '../api/types';
import {
  PageHeader,
  Panel,
  Metric,
  DownloadLink,
  ResultState,
  TaskActivity,
} from '../components/Workspace';
import FileSource from '../components/FileSource';

export default function SingleJsonWorkspace({
  file,
  fileRef,
  onFile,
  onGenerate,
  onClear,
  generating,
  result,
  error,
}: {
  file: File | null;
  fileRef: RefObject<HTMLInputElement>;
  onFile: (files: FileList | null) => void;
  onGenerate: () => void;
  onClear: () => void;
  generating: boolean;
  result: SingleJsonExport | null;
  error: string | null;
}) {
  return (
    <section className="workspace">
      <PageHeader
        title="单文件提取"
        description="从一个 Excel 文件中提取设备数据，生成结构化 JSON。"
        code="01 / SINGLE EXTRACTION"
      />
      <div className="workspace-layout">
        <div className="workspace-center">
          <FileSource
            files={file ? [file] : []}
            fileRef={fileRef}
            onFiles={onFile}
            onClear={onClear}
            busy={generating}
            completed={!!result}
          />
          <TaskActivity
            running={generating}
            error={error}
            completed={!!result}
            source="选择源文件，在右侧开始生成 JSON。"
            detail={`来源：${result?.source_filename || file?.name || '—'} · ${result?.summary?.equipment_count ?? 0} 条设备记录`}
          />
        </div>
        <aside className="inspector">
          <Panel title="处理配置" icon={<Database size={15} />}>
            <div className="inspector-section">
              <div className="section-eyebrow">输入与输出</div>
              <dl className="property-list">
                <dt>源文件</dt>
                <dd title={file?.name}>{file?.name || '未选择'}</dd>
                <dt>解析方式</dt>
                <dd>本地预设规则</dd>
                <dt>输出格式</dt>
                <dd>统一结构 JSON</dd>
              </dl>
              <p className="help-text">按位号与 PID 关联提取设备字段。未提取到的字段填为 TBD，源数据中的 N/A 原样保留。</p>
              <button
                type="button"
                className="work-button primary full"
                disabled={!file || generating}
                onClick={onGenerate}
              >
                {generating ? (
                  <Loader2 size={16} className="animate-spin" />
                ) : (
                  <FileJson size={16} />
                )}{' '}
                {generating ? '正在生成 JSON…' : '生成 JSON'}
              </button>
            </div>
            <div className="inspector-section">
              <h4>处理结果</h4>
              <ResultState running={generating} error={error} completed={!!result}>
                {result && (
                  <>
                    <div className="metric-strip">
                      <Metric label="处理文件" value={String(result.summary?.total_files ?? 1)} />
                      <Metric label="成功文件" value={String(result.summary?.success_count ?? 0)} />
                      <Metric
                        label="设备记录"
                        value={String(result.summary?.equipment_count ?? 0)}
                        tone="ok"
                      />
                    </div>
                    <DownloadLink href={result.download_url}>下载 JSON</DownloadLink>
                    <details className="technical-details">
                      <summary>查看处理摘要</summary>
                      <pre>{JSON.stringify(result.summary ?? {}, null, 2)}</pre>
                    </details>
                  </>
                )}
              </ResultState>
            </div>
          </Panel>
          <div className="inspector-note">
            <FileJson size={15} />
            <p>适用于单张设备数据表。多个文件可使用“设备清单汇总”或“ZIP 批量提取”。</p>
          </div>
        </aside>
      </div>
    </section>
  );
}
