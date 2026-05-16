import { ModelInfo } from '../types';

interface ServiceReq {
  id: string;
  label: string;
}

interface Props {
  models: ModelInfo[];
  services: ServiceReq[];
}

export function ServiceStatusLights({ models, services }: Props) {
  return (
    <div className="flex items-center gap-3 text-xs">
      {services.map((svc) => {
        const model = models.find((m) => m.id === svc.id);
        const running = model?.status === 'running';
        const loading = model?.status === 'loading';
        return (
          <div key={svc.id} className="flex items-center gap-1.5">
            <div
              className={`h-2 w-2 rounded-full transition-colors ${
                loading
                  ? 'bg-amber-400 animate-pulse'
                  : running
                  ? 'bg-emerald-400'
                  : 'bg-gray-300 dark:bg-gray-600'
              }`}
              title={loading ? `${svc.label}: Starting...` : running ? `${svc.label}: Running` : `${svc.label}: Stopped`}
            />
            <span className={`font-medium ${running ? 'text-emerald-700 dark:text-emerald-400' : loading ? 'text-amber-700 dark:text-amber-400' : 'text-gray-400 dark:text-gray-500'}`}>
              {svc.label}
            </span>
          </div>
        );
      })}
    </div>
  );
}
