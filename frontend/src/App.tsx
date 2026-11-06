import './index.css';
import { useState, useRef, useCallback } from 'react';
import { api, batchFailure, errorMessage } from './api/client';
import type {
  Mode,
  SingleJsonExport,
  EquipmentListExport,
  ProjectJsonExport,
  BatchJsonExport,
} from './api/types';
import { AppHeader, SideNav } from './components/AppShell';
import SingleJsonWorkspace from './workspaces/SingleJsonWorkspace';
import EquipmentWorkspace from './workspaces/EquipmentWorkspace';
import ProjectJsonWorkspace from './workspaces/ProjectJsonWorkspace';
import BatchJsonWorkspace from './workspaces/BatchJsonWorkspace';

const excelSuffixes = ['.xls', '.xlsx', '.xlsm'];

export default function App() {
  const [mode, setMode] = useState<Mode>('extract');
  const [singleFile, setSingleFile] = useState<File | null>(null);
  const [singleGenerating, setSingleGenerating] = useState(false);
  const [singleExport, setSingleExport] = useState<SingleJsonExport | null>(null);
  const [singleError, setSingleError] = useState<string | null>(null);
  const [equipmentFiles, setEquipmentFiles] = useState<File[]>([]);
  const [equipmentGenerating, setEquipmentGenerating] = useState(false);
  const [equipmentExport, setEquipmentExport] = useState<EquipmentListExport | null>(null);
  const [equipmentError, setEquipmentError] = useState<string | null>(null);
  const [projectId, setProjectId] = useState<string>('test_data_cleared');
  const [projectPath, setProjectPath] = useState<string>('');
  const [projectGenerating, setProjectGenerating] = useState(false);
  const [projectExport, setProjectExport] = useState<ProjectJsonExport | null>(null);
  const [projectError, setProjectError] = useState<string | null>(null);
  const [batchZipFile, setBatchZipFile] = useState<File | null>(null);
  const [batchGenerating, setBatchGenerating] = useState(false);
  const [batchExport, setBatchExport] = useState<BatchJsonExport | null>(null);
  const [batchError, setBatchError] = useState<string | null>(null);
  const [summaryGenerating, setSummaryGenerating] = useState(false);
  const [batchOutput, setBatchOutput] = useState<'archive' | 'summary'>('archive');
  const [summaryExport, setSummaryExport] = useState<BatchJsonExport | null>(null);
  const [summaryError, setSummaryError] = useState<string | null>(null);
  const singleFileRef = useRef<HTMLInputElement>(null);
  const equipmentFileRef = useRef<HTMLInputElement>(null);
  const batchZipRef = useRef<HTMLInputElement>(null);

  const onSingleFile = useCallback((files: FileList | null) => {
    const file = files?.[0] ?? null;
    if (!file || !excelSuffixes.includes('.' + file.name.split('.').pop()?.toLowerCase())) {
      alert('请选择 .xls / .xlsx / .xlsm 文件');
      return;
    }
    setSingleFile(file);
    setSingleExport(null);
    setSingleError(null);
    setMode('extract');
  }, []);

  const generateSingleJson = useCallback(async () => {
    if (!singleFile) {
      alert('请选择 .xls / .xlsx / .xlsm 文件');
      return;
    }
    const form = new FormData();
    form.append('file', singleFile);
    setSingleGenerating(true);
    setSingleExport(null);
    setSingleError(null);
    try {
      const result = await api
        .post<SingleJsonExport>('/single-json/export', form, { timeout: 300000 })
        .then((r) => r.data);
      setSingleExport(result);
    } catch (error) {
      setSingleError(errorMessage(error, '生成 JSON 失败'));
    } finally {
      setSingleGenerating(false);
    }
  }, [singleFile]);

  const onEquipmentFiles = useCallback((files: FileList | null) => {
    const selected = Array.from(files ?? []).filter((file) =>
      excelSuffixes.includes('.' + file.name.split('.').pop()?.toLowerCase()),
    );
    if (!selected.length) {
      alert('请选择 .xls / .xlsx / .xlsm 文件');
      return;
    }
    setEquipmentFiles(selected);
    setEquipmentExport(null);
    setEquipmentError(null);
    setMode('equipment');
  }, []);

  const generateEquipmentList = useCallback(async () => {
    if (!equipmentFiles.length) {
      alert('请选择 .xls / .xlsx / .xlsm 文件');
      return;
    }
    const form = new FormData();
    equipmentFiles.forEach((file) => form.append('files', file));
    setEquipmentGenerating(true);
    setEquipmentExport(null);
    setEquipmentError(null);
    try {
      const r = await api
        .post<EquipmentListExport>('/equipment-list/export', form, { timeout: 300000 })
        .then((r) => r.data);
      setEquipmentExport(r);
    } catch (error) {
      setEquipmentError(errorMessage(error, '生成 Equipment List 失败'));
    } finally {
      setEquipmentGenerating(false);
    }
  }, [equipmentFiles]);

  const generateProjectJson = useCallback(async () => {
    const normalizedProjectId = projectId.trim();
    const normalizedProjectPath = projectPath.trim();
    if (!normalizedProjectId) {
      alert('请填写 project_id，必要时输入 MinIO 路径');
      return;
    }
    setProjectGenerating(true);
    setProjectExport(null);
    setProjectError(null);
    try {
      const r = await api
        .post<ProjectJsonExport>(
          `/projects/${encodeURIComponent(normalizedProjectId)}/json/export-from-storage`,
          null,
          {
            params: normalizedProjectPath ? { source_prefix: normalizedProjectPath } : undefined,
            timeout: 300000,
          },
        )
        .then((r) => r.data);
      setProjectExport(r);
    } catch (error) {
      setProjectError(errorMessage(error, '项目 JSON 导出失败'));
    } finally {
      setProjectGenerating(false);
    }
  }, [projectId, projectPath]);

  const onBatchZip = useCallback((files: FileList | null) => {
    const file = files?.[0] ?? null;
    if (!file || !file.name.toLowerCase().endsWith('.zip')) {
      alert('请选择 .zip 文件');
      return;
    }
    setBatchZipFile(file);
    setBatchExport(null);
    setBatchError(null);
    setSummaryExport(null);
    setSummaryError(null);
    setMode('batchJson');
  }, []);

  const generateBatchJson = useCallback(async () => {
    if (!batchZipFile) {
      alert('请选择 .zip 文件');
      return;
    }
    const form = new FormData();
    form.append('file', batchZipFile);
    setBatchGenerating(true);
    setBatchExport(null);
    setBatchError(null);
    try {
      const r = await api
        .post<BatchJsonExport>('/batch-json/export', form, { timeout: 300000 })
        .then((r) => r.data);
      setBatchExport(r);
    } catch (error) {
      const failure = batchFailure(error);
      setBatchError(failure.message);
      if (failure.report) setBatchExport({ report: failure.report });
    } finally {
      setBatchGenerating(false);
    }
  }, [batchZipFile]);

  const generateSummaryJson = useCallback(async () => {
    if (!batchZipFile) {
      alert('请选择 .zip 文件');
      return;
    }
    const form = new FormData();
    form.append('file', batchZipFile);
    setSummaryGenerating(true);
    setSummaryExport(null);
    setSummaryError(null);
    try {
      const r = await api
        .post<BatchJsonExport>('/batch-json/export-summary', form, { timeout: 300000 })
        .then((r) => r.data);
      setSummaryExport(r);
    } catch (error) {
      const failure = batchFailure(error);
      setSummaryError(failure.message);
      if (failure.report) setSummaryExport({ report: failure.report });
    } finally {
      setSummaryGenerating(false);
    }
  }, [batchZipFile]);

  const onProjectSelect = useCallback((id: string) => {
    setProjectId(id);
    setProjectPath('');
    setProjectExport(null);
    setProjectError(null);
  }, []);

  return (
    <div className="app-shell">
      <AppHeader />
      <SideNav mode={mode} onMode={setMode} />
      <main className="app-main">
        {mode === 'extract' && (
          <SingleJsonWorkspace
            file={singleFile}
            fileRef={singleFileRef}
            onFile={onSingleFile}
            onGenerate={generateSingleJson}
            onClear={() => {
              setSingleFile(null);
              setSingleExport(null);
              setSingleError(null);
            }}
            generating={singleGenerating}
            result={singleExport}
            error={singleError}
          />
        )}
        {mode === 'equipment' && (
          <EquipmentWorkspace
            files={equipmentFiles}
            fileRef={equipmentFileRef}
            onFiles={onEquipmentFiles}
            onGenerate={generateEquipmentList}
            onClear={() => {
              setEquipmentFiles([]);
              setEquipmentExport(null);
              setEquipmentError(null);
            }}
            generating={equipmentGenerating}
            result={equipmentExport}
            error={equipmentError}
          />
        )}
        {mode === 'projectJson' && (
          <ProjectJsonWorkspace
            projectId={projectId}
            projectPath={projectPath}
            setProjectPath={setProjectPath}
            onGenerate={generateProjectJson}
            onClear={() => {
              setProjectPath('');
              setProjectExport(null);
              setProjectError(null);
            }}
            generating={projectGenerating}
            result={projectExport}
            error={projectError}
            onProjectSelect={onProjectSelect}
          />
        )}
        {mode === 'batchJson' && (
          <BatchJsonWorkspace
            output={batchOutput}
            setOutput={setBatchOutput}
            file={batchZipFile}
            fileRef={batchZipRef}
            onFile={onBatchZip}
            onGenerate={generateBatchJson}
            onGenerateSummary={generateSummaryJson}
            onClear={() => {
              setBatchZipFile(null);
              setBatchExport(null);
              setBatchError(null);
              setSummaryExport(null);
              setSummaryError(null);
            }}
            generating={batchGenerating}
            summaryGenerating={summaryGenerating}
            result={batchExport}
            summaryResult={summaryExport}
            error={batchError}
            summaryError={summaryError}
          />
        )}
      </main>
      <footer className="app-statusbar">
        <span>
          <span className="status-square" />
          {
            {
              extract: '单文件提取',
              equipment: '设备清单汇总',
              projectJson: '项目文件处理',
              batchJson: 'ZIP 批量提取',
            }[mode]
          }
          {mode === 'projectJson' && projectId ? ` / ${projectId}` : ''}
        </span>
        <span>
          {singleGenerating ||
          equipmentGenerating ||
          projectGenerating ||
          batchGenerating ||
          summaryGenerating
            ? '任务处理中'
            : '就绪'}
          <span className="status-separator" />
          本地规则引擎
        </span>
      </footer>
    </div>
  );
}
