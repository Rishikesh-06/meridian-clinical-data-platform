import { useCallback, useEffect, useState } from 'react';
import { api } from './api/client';
import type {
  CatalogOptions,
  DataQualityData,
  MethodologyData,
  OverviewData,
  PrivacyReportData,
  RQ01Data,
} from './api/types';
import { Layout, type NavTab } from './components/Layout';
import { ErrorBanner, LoadingSkeleton } from './components/ui';
import { DataQualityPage } from './pages/DataQualityPage';
import { LandingPage } from './pages/LandingPage';
import { MethodologyPage } from './pages/MethodologyPage';
import { OverviewPage } from './pages/OverviewPage';
import { PrivacyCenterPage } from './pages/PrivacyCenterPage';
import { QueryExplorerPage } from './pages/QueryExplorerPage';
import { RQ01ExplorerPage } from './pages/RQ01ExplorerPage';

const TAB_TO_PATH: Record<NavTab, string> = {
  overview: '/workspace',
  rq01: '/workspace/rq01',
  quality: '/workspace/quality',
  privacy: '/workspace/privacy',
  explorer: '/workspace/query',
  methodology: '/workspace/methodology',
};

function parseRoute(pathname: string): { isLanding: boolean; tab: NavTab } {
  if (pathname === '/' || pathname === '') return { isLanding: true, tab: 'overview' };
  const entry = (Object.entries(TAB_TO_PATH) as Array<[NavTab, string]>).find(
    ([, p]) => pathname.startsWith(p) && p !== '/workspace'
  );
  if (entry) return { isLanding: false, tab: entry[0] };
  if (pathname.startsWith('/workspace')) return { isLanding: false, tab: 'overview' };
  return { isLanding: true, tab: 'overview' };
}

export function App() {
  const initial = parseRoute(window.location.pathname);
  const [isLanding, setIsLanding] = useState(initial.isLanding);
  const [activeTab, setActiveTab] = useState<NavTab>(initial.tab);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [rq01, setRq01] = useState<RQ01Data | null>(null);
  const [quality, setQuality] = useState<DataQualityData | null>(null);
  const [privacy, setPrivacy] = useState<PrivacyReportData | null>(null);
  const [methodology, setMethodology] = useState<MethodologyData | null>(null);
  const [catalog, setCatalog] = useState<CatalogOptions | null>(null);

  useEffect(() => {
    const onPopState = () => {
      const next = parseRoute(window.location.pathname);
      setIsLanding(next.isLanding);
      setActiveTab(next.tab);
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const navigateToLanding = useCallback(() => {
    window.history.pushState({}, '', '/');
    setIsLanding(true);
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, []);

  const navigateToWorkspace = useCallback((tab: NavTab) => {
    window.history.pushState({}, '', TAB_TO_PATH[tab]);
    setActiveTab(tab);
    setIsLanding(false);
    window.scrollTo({ top: 0, behavior: 'auto' });
  }, []);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ov, rq, dq, pr, me, cat] = await Promise.all([
        api.overview(),
        api.rq01(),
        api.dataQuality(),
        api.privacyReport(),
        api.methodology(),
        api.catalogOptions(),
      ]);
      setOverview(ov);
      setRq01(rq);
      setQuality(dq);
      setPrivacy(pr);
      setMethodology(me);
      setCatalog(cat);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : 'Could not reach the Meridian aggregate API. Ensure FastAPI is running on port 8000.'
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  if (isLanding) {
    return (
      <LandingPage
        overview={overview}
        rq01={rq01}
        privacy={privacy}
        apiError={error}
        onNavigateWorkspace={navigateToWorkspace}
      />
    );
  }

  return (
    <Layout
      activeTab={activeTab}
      onSelectTab={navigateToWorkspace}
      onGoHome={navigateToLanding}
    >
      {loading && <LoadingSkeleton />}
      {!loading && error && <ErrorBanner message={error} onRetry={loadAll} />}
      {!loading && !error && (
        <>
          {activeTab === 'overview' && overview && (
            <OverviewPage data={overview} onNavigate={navigateToWorkspace} />
          )}
          {activeTab === 'rq01' && rq01 && <RQ01ExplorerPage data={rq01} />}
          {activeTab === 'quality' && quality && <DataQualityPage data={quality} />}
          {activeTab === 'privacy' && privacy && <PrivacyCenterPage data={privacy} />}
          {activeTab === 'explorer' && catalog && <QueryExplorerPage catalog={catalog} />}
          {activeTab === 'methodology' && methodology && (
            <MethodologyPage data={methodology} />
          )}
        </>
      )}
    </Layout>
  );
}

export default App;
