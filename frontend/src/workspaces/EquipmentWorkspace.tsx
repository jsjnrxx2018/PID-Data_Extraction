import type { RefObject } from 'react';
import { ClipboardList, Database, Loader2 } from 'lucide-react';
import type { EquipmentListExport } from '../api/types';
import {
  PageHeader,
  Panel,
  Metric,
  DownloadLink,
  ResultState,
  TaskActivity,
} from '../components/Workspace';
import FileSource from '../components/FileSource';

export default function EquipmentWorkspace({
  files,
  fileRef,
  onFiles,
  onGenerate,
  onClear,
  generating,
  result,
  error,
}: {
  files: File[];
  fileRef: RefObject<HTMLInputElement>;
  onFiles: (files: FileList | null) => void;
  onGenerate: () => void;
  onClear: () => void;
  generating: boolean;
  result: EquipmentListExport | null;
  error: string | null;
}) {
  const report = result?.report;
  const focusRates = Object.entries(report?.column_fill_rates ?? {}).filter(([key]) =>
    ['2', '9', '18', '19'].includes(key),
  );
  return (
    <section className="workspace">
      <PageHeader
        title="设备清单汇总"
        description="汇总多个 Excel 中的设备信息，生成设备清单与 JSON。"
        code="02 / EQUIPMENT LIST"
      />
      <div className="workspace-layout">
        <div className={`workspace-center${!!result ? ' has-report' : ''}`}>
          <FileSource
            files={files}
            fileRef={fileRef}
            onFiles={onFiles}
            onClear={onClear}
            busy={generating}
            completed={!!result}
            multiple
          />
          {result && (
            <Panel
              className="report-panel"
              title="数据检查"
              icon={<ClipboardList size={15} />}
              meta="本次汇总"
            >
              <div className="report-body">
                <div className="metric-strip">
                  <Metric
                    label="处理文件"
                    value={String(report?.summary?.processed_files ?? files.length)}
                  />
                  <Metric label="有效文件" value={String(result.source_files ?? 0)} tone="ok" />
                  <Metric
                    label="缺位号 / PID"
                    value={String(report?.summary?.files_without_tag_or_pid ?? 0)}
                  />
                  <Metric label="解析失败" value={String(report?.summary?.failed_files ?? 0)} />
                </div>
                {focusRates.length > 0 && (
                  <div className="quality-grid">
                    {focusRates.map(([key, rate]) => (
                      <div key={key}>
                        <span>{rate.name || key}</span>
                        <strong>{Math.round((rate.fill_rate ?? 0) * 100)}%</strong>
                        <progress max="100" value={Math.round((rate.fill_rate ?? 0) * 100)} />
                      </div>
                    ))}
                  </div>
                )}
                {!!report?.files_without_tag_or_pid?.length && (
                  <div className="report-warning">
                    <strong>缺少位号或 PID</strong>
                    <p>{report.files_without_tag_or_pid.join('、')}</p>
                  </div>
                )}
                {!!report?.failed_files?.length && (
                  <div className="report-warning is-error">
                    <strong>解析失败文件</strong>
                    <p>
                      {report.failed_files
                        .map((f) => `${f.source_file || '文件'}：${f.error || '解析失败'}`)
                        .join('；')}
                    </p>
                  </div>
                )}
              </div>
            </Panel>
          )}
          <TaskActivity
            running={generating}
            error={error}
            completed={!!result}
            source="选择需要汇总的文件，在右侧生成设备清单。"
            detail={`有效文件 ${result?.source_files ?? 0} 个 · 写入 ${result?.written_rows ?? 0} 行`}
          />
        </div>
        <aside className="inspector">
          <Panel title="处理配置" icon={<Database size={15} />}>
            <div className="inspector-section">
              <div className="section-eyebrow">输入与输出</div>
              <dl className="property-list">
                <dt>已选文件</dt>
                <dd>{files.length} 个 Excel</dd>
                <dt>校验条件</dt>
                <dd>有效位号与 PID</dd>
                <dt>输出内容</dt>
                <dd>设备清单 Excel / JSON</dd>
              </dl>
              <p className="help-text">仅将识别到有效位号和 PID 的设备记录写入清单。</p>
              <button
                type="button"
                className="work-button primary full"
                disabled={!files.length || generating}
                onClick={onGenerate}
              >
                {generating ? (
                  <Loader2 size={16} className="animate-spin" />
                ) : (
                  <ClipboardList size={16} />
                )}{' '}
                {generating ? '正在生成设备清单…' : '生成设备清单'}
              </button>
            </div>
            <div className="inspector-section">
              <h4>处理结果</h4>
              <ResultState running={generating} error={error} completed={!!result}>
                {result && (
                  <>
                    <div className="metric-strip">
                      <Metric
                        label="已选文件"
                        value={String(result.uploaded_files ?? files.length)}
                      />
                      <Metric label="有效文件" value={String(result.source_files ?? 0)} />
                      <Metric label="写入行数" value={String(result.written_rows ?? 0)} tone="ok" />
                    </div>
                    <div className="download-list">
                      <DownloadLink href={result.download_url}>下载设备清单（Excel）</DownloadLink>
                      {result.json_download_url && (
                        <DownloadLink href={result.json_download_url}>
                          下载设备清单（JSON）
                        </DownloadLink>
                      )}
                    </div>
                  </>
                )}
              </ResultState>
            </div>
          </Panel>
          <div className="inspector-note">
            <ClipboardList size={15} />
            <p>处理前可检查左侧文件列表，重新选择文件会替换当前选择。</p>
          </div>
        </aside>
      </div>
    </section>
  );
}
