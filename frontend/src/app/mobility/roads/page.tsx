"use client";

import { useEffect, useState } from 'react';
import {
  Road,
  Construction,
  Car,
  Accessibility,
  TrendingUp,
  Package,
  Truck,
  Building,
  Calendar,
} from 'lucide-react';
import { domainCardClass } from '@/components/city/presentation';
import { formatSingaporeDate, formatSingaporeDateTime } from '@/services/time';
import {
  fetchRoadWorks,
  fetchRoadOpenings,
  fetchTaxiStands,
  fetchRoadsAnalytics,
  fetchRoadSpeedContext,
  type RoadWork,
  type RoadOpening,
  type TaxiStand,
  type RoadsAnalytics,
  type RoadSpeedContext,
} from '@/services/api';

function formatDate(dateStr: string): string {
  if (!dateStr) return '--';
  try {
    const date = new Date(dateStr);
    if (isNaN(date.getTime())) return dateStr;
    const formatted = formatSingaporeDate(date);
    return formatted === '—' ? dateStr : formatted;
  } catch {
    return dateStr;
  }
}

function getStatusBadge(status: 'active' | 'upcoming' | 'completed') {
  const styles: Record<string, string> = {
    active: 'bg-red-500/20 text-red-700 border-red-500/30',
    upcoming: 'bg-amber-500/20 text-amber-700 border-amber-500/30',
    completed: 'bg-green-500/20 text-green-800 border-green-500/30',
  };
  return (
    <span className={`px-2 py-0.5 text-xs font-medium rounded-full border ${styles[status] || 'bg-slate-200 text-slate-500'}`}>
      {status.charAt(0).toUpperCase() + status.slice(1)}
    </span>
  );
}

function getOwnershipBadge(ownership: string) {
  const colors: Record<string, string> = {
    LTA: 'bg-slate-200 text-slate-900 border-slate-300',
    Private: 'bg-slate-200 text-slate-900 border-slate-300',
    CCS: 'bg-slate-200 text-slate-900 border-slate-300',
    SMRT: 'bg-slate-200 text-slate-900 border-slate-300',
  };
  const style = colors[ownership] || 'bg-slate-200 text-slate-500 border-slate-300';
  return (
    <span className={`px-2 py-0.5 text-xs font-medium rounded-full border ${style}`}>
      {ownership}
    </span>
  );
}

function getBFACheck(isAccessible: boolean) {
  return isAccessible ? (
    <svg className="w-4 h-4 text-emerald-700" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
    </svg>
  ) : (
    <svg className="w-4 h-4 text-slate-500" fill="none" stroke="currentColor" viewBox="0 0 24 24" aria-hidden="true">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
    </svg>
  );
}

function KPICard({ label, value, icon: Icon }: { label: string; value: string | number; icon: React.ComponentType<{ className?: string }> }) {
  return (
    <div className={`${domainCardClass("roads", "p-4")}`}>
      <div className="flex items-center gap-2 text-xs text-white/90 uppercase tracking-wider mb-1">
        <Icon className="h-3 w-3" />
        {label}
      </div>
      <div className="text-2xl font-bold text-white">{value}</div>
    </div>
  );
}

function StatusFilters({ active, onChange, labels }: { active: 'all' | 'active' | 'upcoming'; onChange: (v: 'all' | 'active' | 'upcoming') => void; labels: { all: string; active: string; upcoming: string } }) {
  return (
    <div className="flex flex-wrap gap-2 mb-4">
      {(['all', 'active', 'upcoming'] as const).map((filter) => (
        <button
          key={filter}
          onClick={() => onChange(filter)}
          className={`px-3 py-1.5 text-xs font-medium rounded-full transition-colors ${
            active === filter
              ? 'bg-primary text-obsidian border border-primary-dim'
              : 'text-slate-600 hover:text-slate-900 border border-slate-200'
          }`}
        >
          {labels[filter as keyof typeof labels]}
        </button>
      ))}
    </div>
  );
}

function DataTable<T>({ 
  data, 
  columns, 
  loading, 
  error, 
  emptyMessage 
}: { 
  data: T[]; 
  columns: { key: string; header: string; render: (item: T) => React.ReactNode }[]; 
  loading: boolean; 
  error: string | null; 
  emptyMessage: string; 
}) {
  if (loading && !data.length) {
    return (
      <div className="space-y-3">
        {[...Array(5)].map((_, i) => (
          <div key={i} className="animate-pulse glass-panel p-4 rounded-lg border border-slate-200 flex items-center gap-4">
            <div className="w-8 h-8 bg-slate-200 rounded"></div>
            <div className="flex-1">
              <div className="h-4 bg-slate-200 rounded w-1/2 mb-2"></div>
              <div className="h-3 bg-slate-200 rounded w-1/4"></div>
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (error) {
    return <div className="p-4 text-red-500 text-sm">Failed to load: {error}</div>;
  }

  if (!data.length) {
    return (
      <div className="p-8 text-center text-slate-500">
        {emptyMessage}
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-slate-500 border-b border-slate-200">
            {columns.map((col) => (
              <th key={col.key} className="text-left p-3 font-medium">{col.header}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.map((item, idx) => (
            <tr key={idx} className="border-b border-slate-200 hover:bg-slate-100/30 transition-colors">
              {columns.map((col) => (
                <td key={col.key} className="p-3">{col.render(item)}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function RoadsPage() {
  // Analytics state
  const [analytics, setAnalytics] = useState<RoadsAnalytics | null>(null);
  const [analyticsError, setAnalyticsError] = useState<string | null>(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(true);

  // Road Works state
  const [roadWorks, setRoadWorks] = useState<RoadWork[]>([]);
  const [roadWorksError, setRoadWorksError] = useState<string | null>(null);
  const [roadWorksLoading, setRoadWorksLoading] = useState(true);
  const [worksFilter, setWorksFilter] = useState<'all' | 'active' | 'upcoming'>('all');

  // Road Openings state
  const [roadOpenings, setRoadOpenings] = useState<RoadOpening[]>([]);
  const [roadOpeningsError, setRoadOpeningsError] = useState<string | null>(null);
  const [roadOpeningsLoading, setRoadOpeningsLoading] = useState(true);
  const [openingsFilter, setOpeningsFilter] = useState<'all' | 'active' | 'upcoming'>('all');

  // Car Stands state
  const [taxiStands, setTaxiStands] = useState<TaxiStand[]>([]);
  const [taxiStandsError, setTaxiStandsError] = useState<string | null>(null);
  const [taxiStandsLoading, setTaxiStandsLoading] = useState(true);

  // UI state
  const [activeTab, setActiveTab] = useState<'works' | 'openings' | 'taxi' | 'speed'>('works');

  // Speed Context state
  const [speedContext, setSpeedContext] = useState<RoadSpeedContext | null>(null);
  const [speedContextError, setSpeedContextError] = useState<string | null>(null);
  const [speedContextLoading, setSpeedContextLoading] = useState(true);

  // Fetch Analytics
  useEffect(() => {
    let cancelled = false;
    fetchRoadsAnalytics()
      .then((data) => { if (!cancelled) { setAnalytics(data); setAnalyticsError(null); } })
      .catch((err: Error) => { if (!cancelled) setAnalyticsError(err.message); })
      .finally(() => { if (!cancelled) setAnalyticsLoading(false); });
    return () => { cancelled = true; };
  }, []);

  // Fetch Road Works
  useEffect(() => {
    let cancelled = false;
    fetchRoadWorks(50, 0, worksFilter === 'all' ? undefined : worksFilter)
      .then((data) => { if (!cancelled) { setRoadWorks(data.works); setRoadWorksError(null); } })
      .catch((err: Error) => { if (!cancelled) setRoadWorksError(err.message); })
      .finally(() => { if (!cancelled) setRoadWorksLoading(false); });
    return () => { cancelled = true; };
  }, [worksFilter]);

  // Fetch Road Openings
  useEffect(() => {
    let cancelled = false;
    fetchRoadOpenings(50, 0, openingsFilter === 'all' ? undefined : openingsFilter)
      .then((data) => { if (!cancelled) { setRoadOpenings(data.openings); setRoadOpeningsError(null); } })
      .catch((err: Error) => { if (!cancelled) setRoadOpeningsError(err.message); })
      .finally(() => { if (!cancelled) setRoadOpeningsLoading(false); });
    return () => { cancelled = true; };
  }, [openingsFilter]);

  // Fetch Car Stands
  useEffect(() => {
    let cancelled = false;
    fetchTaxiStands(316, 0)
      .then((data) => { if (!cancelled) { setTaxiStands(data.stands); setTaxiStandsError(null); } })
      .catch((err: Error) => { if (!cancelled) setTaxiStandsError(err.message); })
      .finally(() => { if (!cancelled) setTaxiStandsLoading(false); });
    return () => { cancelled = true; };
  }, []);

  // Fetch Speed Context, and check again while newer readings are being fetched
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = () => {
      fetchRoadSpeedContext()
        .then((data: RoadSpeedContext) => {
          if (cancelled) return;
          setSpeedContext(data);
          setSpeedContextError(null);
          if (data.refreshing) timer = setTimeout(load, 30_000);
        })
        .catch((err: Error) => { if (!cancelled) setSpeedContextError(err.message); })
        .finally(() => { if (!cancelled) setSpeedContextLoading(false); });
    };
    load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, []);

  // Filter data for display
  const filteredWorks = roadWorks;
  const filteredOpenings = roadOpenings;

  return (
    <div className="h-full bg-[var(--color-background)] text-[var(--color-foreground)] p-4 md:p-6 lg:p-8 flex flex-col font-sans">
      <div className="flex flex-col flex-grow min-h-0 overflow-y-auto">
        {/* Header */}
        <div className="mb-6 flex items-center gap-3">
          <Road size={24} className="text-secondary" />
          <h2 className="text-2xl font-heading text-secondary">Road Infrastructure Intelligence</h2>
        </div>

        {/* KPI Summary Section */}
        <section className="mb-6">
          <h3 className="text-lg font-bold text-slate-900 mb-4 flex items-center gap-2">
            <Package size={20} className="text-secondary" />
            <span>Road Infrastructure Overview</span>
          </h3>

          {analyticsLoading && !analytics && (
            <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
              {[...Array(6)].map((_, i) => (
                <div key={i} className="glass-panel p-4 rounded-lg border border-slate-200 animate-pulse">
                  <div className="h-4 bg-slate-200 rounded w-3/4 mb-2"></div>
                  <div className="h-8 bg-slate-200 rounded w-1/3"></div>
                </div>
              ))}
            </div>
          )}

          {analyticsError && !analyticsLoading && (
            <div className="glass-panel p-4 rounded-lg border border-red-500/30 text-red-500 text-sm">
              Failed to load analytics: {analyticsError}
            </div>
          )}

          {analytics && !analyticsLoading && !analyticsError && (
            <div className="lime-lead grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-4">
              <KPICard label="Active Road Works" value={analytics.road_works.active} icon={Construction} />
              <KPICard label="Upcoming Works" value={analytics.road_works.upcoming} icon={TrendingUp} />
              <KPICard label="Road Openings" value={analytics.road_openings.upcoming} icon={Truck} />
              <KPICard label="Car Stands" value={analytics.taxi_stands.total} icon={Car} />
              <KPICard label="BFA Accessible" value={analytics.taxi_stands.bfa_accessible} icon={Accessibility} />
              <KPICard 
                label="Ownership Types" 
                value={Object.keys(analytics.taxi_stands.by_ownership).length} 
                icon={Building} 
              />
            </div>
          )}

          {analytics && !analyticsLoading && !analyticsError && (
            <div className="slate-card mt-4 glass-panel p-4 rounded-lg border border-slate-200">
              <div className="text-xs text-slate-500 mb-2">Ownership Breakdown</div>
              <div className="flex flex-wrap gap-2">
                {Object.entries(analytics.taxi_stands.by_ownership).map(([key, val]) => (
                  <span key={key} className="px-2 py-1 text-xs bg-slate-100 rounded border border-slate-200">
                    {key}: {val}
                  </span>
                ))}
              </div>
            </div>
          )}
        </section>

        {/* Speed Context Section */}
        <section className="mb-6">
          <h3 className="text-lg font-bold text-slate-900 mb-4 flex items-center gap-2">
            <TrendingUp size={20} className="text-primary" />
            <span>Road Speed Context{speedContext && !speedContext.is_stale ? ' (Live)' : ''}</span>
          </h3>

          {speedContext && (speedContext.is_stale || speedContext.refreshing || speedContext.refresh_error) && (
            <div role="status" className="mb-3 rounded-lg border border-amber-500/40 bg-amber-50 p-3 text-sm text-amber-800">
              {speedContext.is_stale && (speedContext.observed_at
                ? `Not live: these speeds come from traffic readings taken ${formatSingaporeDateTime(speedContext.observed_at)} SGT. `
                : 'No traffic readings are available yet. ')}
              {speedContext.refreshing && 'Fetching newer readings from LTA; this takes a few minutes. '}
              {speedContext.refresh_error}
            </div>
          )}

          {speedContextLoading && !speedContext && (
            <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-4">
              {[...Array(5)].map((_, i) => (
                <div key={i} className="glass-panel p-4 rounded-lg border border-slate-200 animate-pulse">
                  <div className="h-4 bg-slate-200 rounded w-3/4 mb-2"></div>
                  <div className="h-6 bg-slate-200 rounded w-1/2"></div>
                </div>
              ))}
            </div>
          )}

          {speedContextError && !speedContextLoading && (
            <div className="glass-panel p-4 rounded-lg border border-red-500/30 text-red-500 text-sm">
              Speed context unavailable: {speedContextError}
            </div>
          )}

          {speedContext && !speedContextLoading && !speedContextError && (
            <div className="space-y-2">
              <div className="text-xs text-slate-500">
                Slowest {Math.min(10, speedContext.roads.length)} of {speedContext.total_roads} roads with at least {speedContext.min_segments} readings, by current average speed.
                {speedContext.excluded_segments > 0 && ` ${speedContext.excluded_segments} road links without a usable speed are left out.`}
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead>
                    <tr className="text-slate-500 border-b border-slate-200">
                      <th className="text-left p-3 font-medium">Road</th>
                      <th className="text-right p-3 font-medium">Current</th>
                      <th className="text-right p-3 font-medium">Segments</th>
                    </tr>
                  </thead>
                  <tbody>
                    {speedContext.roads.slice(0, 10).map((road, idx) => (
                      <tr key={`${road.road}-${idx}`} className="border-b border-slate-200 hover:bg-slate-100/30 transition-colors">
                        <td className="p-3 font-mono text-slate-800 truncate max-w-[200px]" title={road.road}>
                          {road.road}
                        </td>
                        <td className="p-3 text-right font-mono text-slate-800">{road.avg_current_speed.toFixed(1)} km/h</td>
                        <td className="p-3 text-right font-mono text-slate-500">{road.segment_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </section>

        {/* Tabbed Content Area */}
        <div className="mb-6">
          <div className="flex gap-2 mb-4 border-b border-slate-200">
            <button
              onClick={() => setActiveTab('works')}
              className={`px-4 py-2 text-sm font-medium rounded-t-lg transition-colors ${
                activeTab === 'works'
                  ? 'bg-primary/10 text-primary border-b-2 border-primary'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Construction className="w-4 h-4 inline mr-1" />
              Road Works ({roadWorks.length})
            </button>
            <button
              onClick={() => setActiveTab('openings')}
              className={`px-4 py-2 text-sm font-medium rounded-t-lg transition-colors ${
                activeTab === 'openings'
                  ? 'bg-primary/10 text-primary border-b-2 border-primary'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Truck className="w-4 h-4 inline mr-1" />
              Road Openings ({roadOpenings.length})
            </button>
            <button
              onClick={() => setActiveTab('taxi')}
              className={`px-4 py-2 text-sm font-medium rounded-t-lg transition-colors ${
                activeTab === 'taxi'
                  ? 'bg-primary/10 text-primary border-b-2 border-primary'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <Car className="w-4 h-4 inline mr-1" />
              Car Stands ({taxiStands.length})
            </button>
            <button
              onClick={() => setActiveTab('speed')}
              className={`px-4 py-2 text-sm font-medium rounded-t-lg transition-colors ${
                activeTab === 'speed'
                  ? 'bg-primary/10 text-primary border-b-2 border-primary'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <TrendingUp className="w-4 h-4 inline mr-1" />
              Speed Context
            </button>
          </div>

          {/* Tab Content */}
          <div className="glass-panel rounded-b-xl border border-slate-200 border-t-0 overflow-hidden">
            {/* Road Works Tab */}
            {activeTab === 'works' && (
              <div className="p-4">
                <StatusFilters
                  active={worksFilter}
                  onChange={setWorksFilter}
                  labels={{ all: 'All', active: 'Active', upcoming: 'Upcoming' }}
                />
                <DataTable
                  data={filteredWorks}
                  columns={[
                    { key: 'road_name', header: 'Road', render: (w) => <span className="font-mono text-slate-800 truncate max-w-[200px]" title={w.road_name}>{w.road_name}</span> },
                    { key: 'period', header: 'Period', render: (w) => <span className="text-slate-600"><span className="flex items-center gap-1 text-xs"><Calendar className="w-3 h-3 text-slate-500" />{formatDate(w.start_date)} – {formatDate(w.end_date)}</span></span> },
                    { key: 'svc_dept', header: 'Dept', render: (w) => <span className="text-slate-500 text-xs truncate max-w-[120px]">{w.svc_dept}</span> },
                    { key: 'status', header: 'Status', render: (w) => getStatusBadge(w.is_active ? 'active' : w.is_upcoming ? 'upcoming' : 'completed') },
                  ]}
                  loading={roadWorksLoading}
                  error={roadWorksError}
                  emptyMessage="No road works found for this filter"
                />
              </div>
            )}

            {/* Road Openings Tab */}
            {activeTab === 'openings' && (
              <div className="p-4">
                <StatusFilters
                  active={openingsFilter}
                  onChange={setOpeningsFilter}
                  labels={{ all: 'All', active: 'Active', upcoming: 'Upcoming' }}
                />
                <DataTable
                  data={filteredOpenings}
                  columns={[
                    { key: 'road_name', header: 'Road', render: (o) => <span className="font-mono text-slate-800 truncate max-w-[200px]" title={o.road_name}>{o.road_name}</span> },
                    { key: 'period', header: 'Period', render: (o) => <span className="text-slate-600"><span className="flex items-center gap-1 text-xs"><Calendar className="w-3 h-3 text-slate-500" />{formatDate(o.start_date)} – {formatDate(o.end_date)}</span></span> },
                    { key: 'svc_dept', header: 'Dept', render: (o) => <span className="text-slate-500 text-xs truncate max-w-[120px]">{o.svc_dept}</span> },
                    { key: 'status', header: 'Status', render: (o) => getStatusBadge(o.is_active ? 'active' : o.is_upcoming ? 'upcoming' : 'completed') },
                  ]}
                  loading={roadOpeningsLoading}
                  error={roadOpeningsError}
                  emptyMessage="No road openings found for this filter"
                />
              </div>
            )}

            {/* Car Stands Tab */}
            {activeTab === 'taxi' && (
              <div className="p-4">
                <div className="flex flex-wrap gap-2 mb-4">
                  <label className="flex items-center gap-2 text-sm cursor-pointer">
                    <input type="checkbox" className="w-4 h-4 accent-blue-500" />
                    <Accessibility className="w-4 h-4" /> BFA Only
                  </label>
                </div>
                <DataTable
                  data={taxiStands}
                  columns={[
                    { key: 'taxi_code', header: 'Code', render: (s) => <span className="font-mono text-slate-900">{s.taxi_code}</span> },
                    { key: 'name', header: 'Name', render: (s) => <span className="text-slate-800 truncate max-w-[250px]" title={s.name}>{s.name}</span> },
                    { key: 'type', header: 'Type', render: (s) => <span className="text-slate-600 text-xs capitalize">{s.type.toLowerCase()}</span> },
                    { key: 'ownership', header: 'Ownership', render: (s) => getOwnershipBadge(s.ownership) },
                    { key: 'bfa', header: 'BFA', render: (s) => <span className="text-center">{getBFACheck(s.is_bfa_accessible)}</span> },
                  ]}
                  loading={taxiStandsLoading}
                  error={taxiStandsError}
                  emptyMessage="No taxi stands found"
                />
              </div>
            )}

            {/* Speed Context Tab */}
            {activeTab === 'speed' && (
              <div className="p-4">
                {speedContextLoading && !speedContext && (
                  <div className="grid grid-cols-2 md:grid-cols-4 lg:grid-cols-5 gap-4">
                    {[...Array(5)].map((_, i) => (
                      <div key={i} className="glass-panel p-4 rounded-lg border border-slate-200 animate-pulse">
                        <div className="h-4 bg-slate-200 rounded w-3/4 mb-2"></div>
                        <div className="h-6 bg-slate-200 rounded w-1/2"></div>
                      </div>
                    ))}
                  </div>
                )}

                {speedContextError && !speedContextLoading && (
                  <div className="p-4 text-red-500 text-sm">Speed context unavailable: {speedContextError}</div>
                )}

                {speedContext && !speedContextLoading && !speedContextError && (
                  <div className="space-y-2">
                    <div className="text-xs text-slate-500">
                      Slowest {Math.min(10, speedContext.roads.length)} of {speedContext.total_roads} roads with at least {speedContext.min_segments} readings, by current average speed.
                {speedContext.excluded_segments > 0 && ` ${speedContext.excluded_segments} road links without a usable speed are left out.`}
                    </div>
                    <div className="overflow-x-auto">
                      <table className="w-full text-sm">
                        <thead>
                          <tr className="text-slate-500 border-b border-slate-200">
                            <th className="text-left p-3 font-medium">Road</th>
                            <th className="text-right p-3 font-medium">Current</th>
                            <th className="text-right p-3 font-medium">Segments</th>
                          </tr>
                        </thead>
                        <tbody>
                          {speedContext.roads.slice(0, 10).map((road, idx) => (
                            <tr key={`${road.road}-${idx}`} className="border-b border-slate-200 hover:bg-slate-100/30 transition-colors">
                              <td className="p-3 font-mono text-slate-800 truncate max-w-[200px]" title={road.road}>{road.road}</td>
                              <td className="p-3 text-right font-mono text-slate-800">{road.avg_current_speed.toFixed(1)} km/h</td>
                              <td className="p-3 text-right font-mono text-slate-500">{road.segment_count}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
