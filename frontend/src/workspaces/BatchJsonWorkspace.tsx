import type { RefObject } from 'react';
import { AlertCircle, Database, FileArchive, FileJson, Loader2 } from 'lucide-react';
import type { BatchJsonExport, BatchJsonReport, BatchJsonFile } from '../api/types';
import {
  PageHeader,
  Panel,
  Metric,
  DownloadLink,
  ResultState,
  TaskActivity,
} from '../components/Workspace';
import FileSource from '../components/FileSource';

function batchFailures(report?: BatchJsonReport): BatchJsonFile[] {
  return report?.failures?.length
    ? report.failures
    : (report?.files ?? []).filter((file) => file.status === 'failed');
}

export default function BatchJsonWorkspace({
  output,
  setOutput,
  file,
  fileRef,
  onFile,
  onGenerate,
  onGenerateSummary,
  onClear,
  generating,
  summaryGenerating,
  result,
  summaryResult,
  error,
  summaryError,
}: {
  output: 'archive' | 'summary';
  setOutput: (value: 'archive' | 'summary') => void;
  file: File | null;
  fileRef: RefObject<HTMLInputElement>;
  onFile: (files: FileList | null) => void;
  onGenerate: () => void;
  onGenerateSummary: () => void;
  onClear: () => void;
  generating: boolean;
  summaryGenerating: boolean;
  result: BatchJsonExport | null;
  summaryResult: BatchJsonExport | null;
  error: string | null;
  summaryError: string | null;
}) {
  const busy = generating || summaryGenerating;
  const selectedResult = output === 'archive' ? result : summaryResult;
  const selectedError = output === 'archive' ? error : summaryError;
  const stats = selectedResult?.report?.summary;
  const failures = batchFailures(selectedResult?.report);
  const success = stats?.success_count ?? 0;
  const parsed = stats?.parsed_count ?? success;
  const failed = stats?.failed_count ?? failures.length;
  const allFailed = !!selectedResult && parsed === 0 && failed > 0;
  const displayError = selectedError || (allFailed ? '全部文件解析失败，未生成可下载结果' : null);
  const warning = parsed > 0 && failed > 0 ? '部分文件解析失败，请查看左侧明细' : undefined;
  const canDownload = !displayError && parsed > 0 && selectedResult?.download_url;

  return (
    <section className="workspace">
      <PageHeader
        title="ZIP 批量提取"
        description="递归解析压缩包中的 Excel，生成独立 JSON 包或汇总文件。"
        code="04 / BATCH EXTRACTION"
      />
      <div className="workspace-layout">
        <div className={`workspace-center${failures.length ? ' has-report' : ''}`}>
          <FileSource
            files={file ? [file] : []}
            fileRef={fileRef}
            onFiles={onFile}
            onClear={onClear}
            busy={busy}
            completed={!!selectedResult}
            zip
          />
          {failures.length > 0 && (
            <Panel
              className="report-panel"
              title="未完成的文件"
              icon={<AlertCircle size={15} />}
              meta={`${failures.length} 个文件`}
            >
              <div className="work-table-scroll">
                <table className="work-table">
                  <thead>
                    <tr>
                      <th>文件</th>
                      <th>原因</th>
                    </tr>
                  </thead>
                  <tbody>
                    {failures.map((f, i) => (
                      <tr key={i}>
                        <td className="report-file-name" title={f.source_file}>
                          {f.source_file || '—'}
                        </td>
                        <td>{f.error || f.reason || '解析失败'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          )}
          <TaskActivity
            running={busy}
            error={displayError}
            warning={warning}
            completed={!!selectedResult}
            source="选择 ZIP 文件，在右侧选择输出方式并开始生成。"
            detail={`处理 ${stats?.total_files ?? 0} 个文件 · 成功 ${success} 个 · 失败 ${failed} 个`}
          />
        </div>
        <aside className="inspector">
          <Panel title="处理配置" icon={<Database size={15} />}>
            <div className="inspector-section">
              <dl className="property-list">
                <dt>源文件</dt>
                <dd title={file?.name}>{file?.name || '未选择'}</dd>
                <dt>扫描方式</dt>
                <dd>递归扫描所有子目录</dd>
              </dl>
              <fieldset className="output-options" disabled={busy}>
                <legend>输出方式</legend>
                <label className={output === 'archive' ? 'is-selected' : ''}>
                  <input
                    type="radio"
                    name="batch-output"
                    value="archive"
                    checked={output === 'archive'}
                    onChange={() => setOutput('archive')}
                  />
                  <span>
                    <strong>独立 JSON 压缩包</strong>
                    <small>每个 Excel 生成一个 JSON</small>
                  </span>
                  <FileArchive size={17} />
                </label>
                <label className={output === 'summary' ? 'is-selected' : ''}>
                  <input
                    type="radio"
                    name="batch-output"
                    value="summary"
                    checked={output === 'summary'}
                    onChange={() => setOutput('summary')}
                  />
                  <span>
                    <strong>汇总 JSON 文件</strong>
                    <small>将全部结果合并为一个文件</small>
                  </span>
                  <FileJson size={17} />
                </label>
              </fieldset>
              <button
                type="button"
                className="work-button primary full"
                disabled={!file || busy}
                onClick={output === 'archive' ? onGenerate : onGenerateSummary}
              >
                {busy ? <Loader2 size={16} className="animate-spin" /> : <FileJson size={16} />}{' '}
                {busy
                  ? '正在批量提取…'
                  : output === 'archive'
                    ? '生成 JSON 压缩包'
                    : '生成汇总 JSON'}
              </button>
            </div>
            <div className="inspector-section">
              <h4>处理结果</h4>
              <ResultState
                running={busy}
                error={displayError}
                warning={warning}
                completed={!!selectedResult}
              />
              {!busy && selectedResult && (
                <>
                  <div className="metric-strip">
                    <Metric label="处理文件" value={String(stats?.total_files ?? 0)} />
                    <Metric
                      label="成功"
                      value={String(success)}
                      tone={success > 0 ? 'ok' : undefined}
                    />
                    <Metric label="失败" value={String(failed)} />
                  </div>
                  {!!stats?.missing_pid_count && (
                    <p className="help-text">
                      另有 {stats.missing_pid_count} 个文件缺少有效位号或 PID，未写入设备记录。
                    </p>
                  )}
                  {canDownload && (
                    <>
                      <DownloadLink href={canDownload}>
                        {output === 'archive' ? '下载 JSON 压缩包' : '下载汇总 JSON'}
                      </DownloadLink>
                      <p className="help-text">
                        {output === 'archive'
                          ? '压缩包仅包含提取结果 JSON，不附加报告文件。'
                          : '汇总文件采用与其他功能一致的 JSON 核心结构。'}
                      </p>
                    </>
                  )}
                </>
              )}
            </div>
          </Panel>
          <div className="inspector-note">
            <FileArchive size={15} />
            <p>ZIP 内支持多层目录，以及 .xls、.xlsx 和 .xlsm 文件。</p>
          </div>
        </aside>
      </div>
    </section>
  );
}
