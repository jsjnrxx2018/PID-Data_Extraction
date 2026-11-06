import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, ClipboardList, Database, Folder, Loader2, RotateCcw } from 'lucide-react';
import { api } from '../api/client';
import type { ProjectJsonExport } from '../api/types';
import {
  PageHeader,
  Panel,
  Metric,
  DownloadLink,
  ResultState,
  TaskActivity,
} from '../components/Workspace';
import ProjectFiles from '../components/project/ProjectFiles';
import ProjectPathPicker from '../components/project/ProjectPathPicker';

export default function ProjectJsonWorkspace({
  projectId,
  projectPath,
  setProjectPath,
  onGenerate,
  onClear,
  generating,
  result,
  error,
  onProjectSelect,
}: {
  projectId: string;
  projectPath: string;
  setProjectPath: (value: string) => void;
  onGenerate: () => void;
  onClear: () => void;
  generating: boolean;
  result: ProjectJsonExport | null;
  error: string | null;
  onProjectSelect: (projectId: string) => void;
}) {
  const [filesBusy, setFilesBusy] = useState(false);
  const [projectFolders, setProjectFolders] = useState<string[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectsError, setProjectsError] = useState('');
  const requestId = useRef(0);
  const loadProjects = useCallback(async () => {
    const id = ++requestId.current;
    setProjectsLoading(true);
    setProjectsError('');
    try {
      const { data } = await api.get<{ items: { name: string; is_dir: boolean }[] }>(
        '/storage/projects',
      );
      if (id === requestId.current)
        setProjectFolders(data.items.filter((i) => i.is_dir).map((i) => i.name));
    } catch {
      if (id === requestId.current) setProjectsError('项目列表读取失败，请刷新重试');
    } finally {
      if (id === requestId.current) setProjectsLoading(false);
    }
  }, []);
  useEffect(() => {
    void loadProjects();
    return () => {
      ++requestId.current;
    };
  }, [loadProjects]);
  const onProjectsListed = useCallback((names: string[]) => {
    setProjectFolders(names);
    setProjectsError('');
  }, []);
  const valid = projectFolders.includes(projectId);
  const locked = generating || filesBusy;
  const summary = result?.report?.summary;
  const total = summary?.total_files ?? result?.source_files ?? 0;
  const success = summary?.success_count ?? result?.success_files ?? 0;
  const failed = summary?.failed_count ?? result?.failed_files ?? 0;
  const missing = summary?.missing_pid_count ?? result?.missing_pid_files ?? 0;
  const count = summary?.equipment_count ?? result?.equipment_count ?? 0;
  const duplicates = summary?.duplicate_count ?? 0;
  const sourceDescription = result
    ? `${result.project_id} / ${result.source_prefix || '项目根目录'}`
    : '';
  return (
    <section className="workspace">
      <PageHeader
        title="项目文件处理"
        description="管理项目文件，完成数据清洗与结构化导出。"
        code="03 / PROJECT PROCESSING"
      />
      <div className="workspace-layout project-layout">
        <div className={`workspace-center${!!result?.report?.files?.length ? ' has-report' : ''}`}>
          <ProjectFiles
            projectId={projectId.trim()}
            projectNames={projectFolders}
            refreshToken={result?.file_id}
            disabled={generating}
            onScanPath={setProjectPath}
            onBusyChange={setFilesBusy}
            onProjectSelect={onProjectSelect}
            onProjectsListed={onProjectsListed}
          />
          {result?.report?.files?.length ? (
            <Panel
              className="report-panel"
              title="逐文件处理结果"
              icon={<ClipboardList size={15} />}
              meta={`${result.report.files.length} 条记录`}
            >
              <div className="work-table-scroll report-table-scroll">
                <table className="work-table">
                  <thead>
                    <tr>
                      <th>文件</th>
                      <th>状态</th>
                      <th>设备</th>
                      <th>说明</th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.report.files.map((item, i) => (
                      <tr key={i}>
                        <td className="report-file-name" title={item.source_file}>
                          {item.source_file}
                        </td>
                        <td className="nowrap">
                          {{
                            success: '成功',
                            failed: '失败',
                            missing_pid: '缺少 PID',
                            duplicate: '重复跳过',
                          }[item.status ?? ''] ||
                            item.status ||
                            '—'}
                        </td>
                        <td>{item.equipment_count ?? 0}</td>
                        <td>{item.reason || item.error || '—'}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>
          ) : null}
          <TaskActivity
            running={generating}
            error={error}
            completed={!!result}
            source="浏览项目文件，确认右侧扫描范围后开始处理。"
            detail={`${sourceDescription} · 成功 ${success} 个，失败 ${failed} 个，设备记录 ${count} 条`}
          />
        </div>
        <aside className="inspector">
          <Panel title="处理配置" icon={<Database size={15} />}>
            <div className="inspector-section">
              <label className="field-label" htmlFor="project-id">
                当前项目<span>必选</span>
              </label>
              <div className="project-folder-select">
                <select
                  id="project-id"
                  aria-label="选择项目文件夹"
                  value={projectId}
                  disabled={locked || projectsLoading}
                  onChange={(e) => onProjectSelect(e.target.value)}
                >
                  <option value="">{projectsLoading ? '正在读取项目…' : '请选择项目'}</option>
                  {projectId && !valid && (
                    <option value={projectId} disabled>
                      {projectId}（不可用）
                    </option>
                  )}
                  {projectFolders.map((name) => (
                    <option key={name} value={name}>
                      {name}
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  className="icon-button"
                  aria-label="刷新项目列表"
                  title="刷新项目列表"
                  disabled={locked || projectsLoading}
                  onClick={() => void loadProjects()}
                >
                  <RotateCcw size={15} />
                </button>
              </div>
              {projectsError && (
                <p className="field-error" role="alert">
                  {projectsError}
                </p>
              )}
              <label className="field-label" htmlFor="project-path">
                扫描目录
              </label>
              <ProjectPathPicker
                projectId={projectId}
                value={projectPath}
                onChange={setProjectPath}
                disabled={locked || !valid}
              />
              <button
                type="button"
                className="text-button"
                disabled={locked || !projectPath}
                onClick={onClear}
              >
                恢复项目根目录
              </button>
              <div className="scan-scope">
                <span>当前扫描范围</span>
                <strong title={`${projectId} / ${projectPath || '项目根目录'}`}>
                  {projectId || '未选择项目'} / {projectPath || '项目根目录'}
                </strong>
              </div>
              <div className="section-eyebrow">输出内容</div>
              <ul className="output-list">
                <li>
                  <Check size={14} />
                  清洗后的 Excel
                </li>
                <li>
                  <Check size={14} />
                  项目 JSON
                </li>
                <li>
                  <Check size={14} />
                  设备清单 Excel
                </li>
              </ul>
              <button
                type="button"
                className="work-button primary full"
                disabled={locked || projectsLoading || !valid || !!projectsError}
                onClick={onGenerate}
              >
                {generating ? (
                  <Loader2 size={16} className="animate-spin" />
                ) : (
                  <Database size={16} />
                )}{' '}
                {generating ? '正在处理项目…' : '开始项目处理'}
              </button>
            </div>
            <div className="inspector-section">
              {!generating && !error && result && (
                <div className="download-list project-download-actions">
                  <DownloadLink href={result.download_url}>下载项目 JSON</DownloadLink>
                  {result.equipment_list_download_url && (
                    <DownloadLink href={result.equipment_list_download_url}>
                      下载设备清单
                    </DownloadLink>
                  )}
                </div>
              )}
              <h4>最近处理结果</h4>
              <ResultState running={generating} error={error} completed={!!result}>
                {result && (
                  <>
                    <p className="result-source" title={sourceDescription}>
                      {sourceDescription}
                    </p>
                    <div className="metric-strip">
                      <Metric label="成功" value={String(success)} tone="ok" />
                      <Metric label="失败" value={String(failed)} />
                      <Metric label="设备记录" value={String(count)} />
                    </div>
                    <div className="result-extra">
                      共 {total} 个文件 · 重复跳过 {duplicates} 个 · 缺少 PID {missing} 个
                    </div>
                    <details className="technical-details">
                      <summary>查看输出详情</summary>
                      <DownloadLink href={result.latest_url}>下载最新项目 JSON</DownloadLink>
                      <p>{result.filename}</p>
                      <p>存储位置：{result.storage_prefix || '—'}</p>
                      <pre>{JSON.stringify(summary ?? {}, null, 2)}</pre>
                    </details>
                  </>
                )}
              </ResultState>
            </div>
          </Panel>
          <div className="inspector-note">
            <Folder size={15} />
            <p>浏览目录与扫描目录分别设置。在文件仓库点击“设为扫描目录”，可更新本次处理范围。</p>
          </div>
        </aside>
      </div>
    </section>
  );
}
