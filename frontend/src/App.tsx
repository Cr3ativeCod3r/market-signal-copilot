import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { shouldRetry } from "./api/client";
import { Shell } from "./layout/Shell";
import { BacktestsPage } from "./pages/BacktestsPage";
import { DataQualityPage } from "./pages/DataQualityPage";
import { NotFoundPage } from "./pages/NotFoundPage";
import { SignalsPage } from "./pages/SignalsPage";
import { TickerPage } from "./pages/TickerPage";
import { WatchlistsPage } from "./pages/WatchlistsPage";

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: shouldRetry, staleTime: 60_000, refetchOnWindowFocus: false },
    },
  });
}

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<Shell />}>
        <Route index element={<SignalsPage />} />
        <Route path="tickers/:symbol" element={<TickerPage />} />
        <Route path="watchlists" element={<WatchlistsPage />} />
        <Route path="backtests" element={<BacktestsPage />} />
        <Route path="data-quality" element={<DataQualityPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  );
}

export function App() {
  const [client] = useState(createQueryClient);
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
