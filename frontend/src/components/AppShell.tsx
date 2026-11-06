import { useEffect, useState } from 'react';
import {
  Layers3,
  FileJson,
  ClipboardList,
  Folder,
  FileArchive,
  ChevronRight,
  Database,
} from 'lucide-react';
import { api } from '../api/client';
import type { Mode } from '../api/types';

export function AppHeader() {
  const [health, setHealth] = useState<'checking' | 'online' | 'offline'>('checking');
  useEffect(() => {
    const controller = new AbortController();
    const check = async () => {
      try {
        const { data } = await api.get('/health', { signal: controller.signal, timeout: 8000 });
        if (!controller.signal.aborted) setHealth(data.status === 'ok' ? 'online' : 'offline');
      } catch {
        if (!controller.signal.aborted) setHealth('offline');
      }
    };
    void check();
    const timer = setInterval(() => void check(), 30000);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, []);
  return (
    <header className="app-topbar">
      <div className="app-brand">
        <Layers3 size={24} />
        <h1>PID 数据处理工作台</h1>
        <span className="app-edition">ENGINEERING WORKSPACE</span>
      </div>
      <span className={`service-state ${health}`} role="status">
        <i />
        {health === 'online'
          ? '服务已连接'
          : health === 'offline'
            ? '服务连接异常'
            : '正在连接服务'}
      </span>
    </header>
  );
}

export function SideNav({ mode, onMode }: { mode: Mode; onMode: (mode: Mode) => void }) {
  const items = [
    {
      id: 'extract' as Mode,
      label: '单文件提取',
      icon: <FileJson size={18} />,
      desc: 'Excel → JSON',
    },
    {
      id: 'equipment' as Mode,
      label: '设备清单汇总',
      icon: <ClipboardList size={18} />,
      desc: '多个 Excel → 设备清单',
    },
    {
      id: 'projectJson' as Mode,
      label: '项目文件处理',
      icon: <Folder size={18} />,
      desc: '项目清洗与结构化导出',
    },
    {
      id: 'batchJson' as Mode,
      label: 'ZIP 批量提取',
      icon: <FileArchive size={18} />,
      desc: 'ZIP → JSON',
    },
  ];
  return (
    <aside className="side-nav">
      <div className="nav-section-label">
        数据处理<span>WORKSPACE</span>
      </div>
      <nav aria-label="功能导航">
        {items.map((item) => (
          <button
            type="button"
            key={item.id}
            title={item.label}
            aria-label={item.label}
            aria-current={mode === item.id ? 'page' : undefined}
            onClick={() => onMode(item.id)}
            className={`nav-item ${mode === item.id ? 'is-active' : ''}`}
          >
            {item.icon}
            <span>
              <strong>{item.label}</strong>
              <small>{item.desc}</small>
            </span>
            {mode === item.id && <ChevronRight size={13} className="nav-active-arrow" />}
          </button>
        ))}
      </nav>
      <div className="nav-foot">
        <Database size={15} />
        <span>
          规则引擎 · 本地处理<small>Excel 数据提取 / PID</small>
        </span>
      </div>
    </aside>
  );
}
