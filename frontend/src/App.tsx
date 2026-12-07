import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, useState, type ReactElement } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";

import { Layout } from "./components/Layout";
import { LoadingState } from "./components/StateMessage";
import { AuthProvider } from "./context/AuthContext";
import { ThemeProvider } from "./context/ThemeContext";

const OverviewPage = lazy(() => import("./pages/OverviewPage"));
const StockoutPage = lazy(() => import("./pages/StockoutPage"));
const ExpiryPage = lazy(() => import("./pages/ExpiryPage"));
const RedistributionPage = lazy(() => import("./pages/RedistributionPage"));
const ProcurementPage = lazy(() => import("./pages/ProcurementPage"));
const AssistantPage = lazy(() => import("./pages/AssistantPage"));

export function AppRoutes(): ReactElement {
  return (
    <Layout>
      <Suspense fallback={<LoadingState message="Loading MediSync view..." />}>
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/stockouts" element={<StockoutPage />} />
          <Route path="/expiry" element={<ExpiryPage />} />
          <Route path="/redistribution" element={<RedistributionPage />} />
          <Route path="/procurement" element={<ProcurementPage />} />
          <Route path="/assistant" element={<AssistantPage />} />
        </Routes>
      </Suspense>
    </Layout>
  );
}

/**
 * Root MediSync application with React Query caching, theme tokens, JWT auth, and lazy routes.
 */
export function App(): ReactElement {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      }),
  );

  return (
    <QueryClientProvider client={queryClient}>
      <ThemeProvider>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </ThemeProvider>
    </QueryClientProvider>
  );
}

export default App;
