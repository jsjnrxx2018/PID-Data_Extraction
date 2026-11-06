import axios from 'axios';
import type { BatchJsonReport } from './types';

export const api = axios.create({ baseURL: '/api', timeout: 120000 });
// File management keeps its longer timeout for large uploads.
export const projectFilesApi = axios.create({ baseURL: '/api', timeout: 300000 });

export function errorMessage(error: unknown, fallback: string): string {
  const detail = axios.isAxiosError(error) ? error.response?.data?.detail : null;
  return typeof detail === 'string' ? detail : fallback;
}

export function batchFailure(error: unknown): { message: string; report?: BatchJsonReport } {
  const detail = axios.isAxiosError(error) ? error.response?.data?.detail : null;
  if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
    return {
      message: typeof detail.message === 'string' ? detail.message : '批量导出 JSON 失败',
      report: detail.report,
    };
  }
  return { message: typeof detail === 'string' ? detail : '批量导出 JSON 失败' };
}
