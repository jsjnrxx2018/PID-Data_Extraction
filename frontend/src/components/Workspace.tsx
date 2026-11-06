import type { ReactNode } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  ClipboardList,
  Download,
  FileJson,
  Loader2,
} from 'lucide-react';

export function PageHeader({
  title,
  description,
  code,
}: {
  title: string;
  description: string;
  code: string;
}) {
  return (
    <header className="workspace-header">
      <div>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
      <span className="workspace-code">{code}</span>
    </header>
  );
}

export function Panel({
  title,
  icon,
  meta,
  className = '',
  children,
}: {
  title: string;
  icon?: ReactNode;
  meta?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return (
    <section className={`work-panel ${className}`}>
      <div className="panel-heading">
        <h3>
          {icon}
          {title}
        </h3>
        {meta && <span className="panel-meta">{meta}</span>}
      </div>
      {children}
    </section>
  );
}

export function Metric({ label, value, tone }: { label: string; value: string; tone?: 'ok' }) {
  return (
    <div className={`metric ${tone === 'ok' ? 'is-ok' : ''}`}>
      <span>{label}</span>
      <strong>{value}</strong>
    </div>
  );
}

export function DownloadLink({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} download className="work-button download-button">
      <Download size={15} />
      {children}
    </a>
  );
}

export function ResultState({
  running,
  error,
  warning,
  completed,
  children,
}: {
  running: boolean;
  error: string | null;
  warning?: string;
  completed: boolean;
  children?: ReactNode;
}) {
  return (
    <div className="result-state" aria-live="polite">
      {running ? (
        <div className="state-banner is-running">
          <Loader2 size={16} className="animate-spin" />
          正在处理，请稍候
        </div>
      ) : error ? (
        <div className="state-banner is-error" role="alert">
          <AlertCircle size={16} />
          <span>{error}</span>
        </div>
      ) : completed ? (
        <>
          <div className={`state-banner ${warning ? 'is-warning' : 'is-success'}`}>
            {warning ? <AlertCircle size={16} /> : <CheckCircle2 size={16} />}
            <span>{warning || '处理完成'}</span>
          </div>
          {children}
        </>
      ) : (
        <div className="result-placeholder">
          <FileJson size={23} />
          <span>尚未生成结果</span>
          <small>完成处理后，可在这里下载文件。</small>
        </div>
      )}
    </div>
  );
}

export function TaskActivity({
  running,
  error,
  warning,
  completed,
  source,
  detail,
}: {
  running: boolean;
  error: string | null;
  warning?: string;
  completed: boolean;
  source: string;
  detail?: string;
}) {
  return (
    <Panel
      title="处理状态"
      icon={<ClipboardList size={15} />}
      className="activity-panel"
      meta={
        running ? '处理中' : error ? '失败' : completed ? (warning ? '部分失败' : '已完成') : '就绪'
      }
    >
      <div className="activity-body" aria-live="polite">
        <span
          className={`activity-marker ${error ? 'is-error' : running ? 'is-running' : completed ? (warning ? 'is-warning' : 'is-success') : ''}`}
        />
        <div>
          <strong>
            {running
              ? '正在提取与整理数据'
              : error
                ? '本次处理未完成'
                : completed
                  ? warning
                    ? '处理完成，存在失败文件'
                    : '本次处理已完成'
                  : '等待开始处理'}
          </strong>
          <p>
            {running
              ? '文件较多时可能需要几分钟，请保持页面打开。'
              : error || (completed ? detail : source)}
          </p>
        </div>
        {running && <Loader2 size={16} className="animate-spin" />}
      </div>
    </Panel>
  );
}
