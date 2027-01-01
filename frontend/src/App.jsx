import React, { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Lenis from "lenis";
import { UserSessionProvider } from "./context/UserSessionContext";
import UserLayout from "./layouts/UserLayout";
import AdminLayout from "./layouts/AdminLayout";
import ToastContainer from "./components/Toast";
import HomePage from "./pages/HomePage";
import AuthOnboardingPage from "./pages/AuthOnboardingPage";
import BrowsePage from "./pages/BrowsePage";
import MovieDetailPage from "./pages/MovieDetailPage";
import ChatAIPage from "./pages/ChatAIPage";
import ProfilePage from "./pages/ProfilePage";
import SystemPageWrapper from "./pages/SystemPageWrapper";

export default function App() {
  // Smooth scroll bằng Lenis (tôn trọng prefers-reduced-motion và dọn sạch khi unmount)
  useEffect(() => {
    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (prefersReduced) return undefined;

    const lenis = new Lenis({
      smoothWheel: true,
      lerp: 0.1,
    });

    let rafId = 0;
    const raf = (time) => {
      lenis.raf(time);
      rafId = requestAnimationFrame(raf);
    };
    rafId = requestAnimationFrame(raf);

    return () => {
      cancelAnimationFrame(rafId);
      lenis.destroy();
    };
  }, []);

  return (
    <UserSessionProvider>
      <BrowserRouter>
        <Routes>
          {/* WEB NGƯỜI DÙNG (VIEWER PORTAL) */}
          <Route element={<UserLayout />}>
            <Route path="/" element={<HomePage />} />
            <Route path="/auth" element={<AuthOnboardingPage />} />
            <Route path="/onboarding" element={<AuthOnboardingPage />} />
            <Route path="/browse" element={<BrowsePage />} />
            <Route path="/movie/:id" element={<MovieDetailPage />} />
            <Route path="/chat" element={<ChatAIPage />} />
            <Route path="/me/profile" element={<ProfilePage />} />
            <Route path="/profile" element={<ProfilePage />} />
          </Route>

          {/* WEB QUẢN TRỊ VIÊN (ADMIN CONSOLE) */}
          <Route path="/admin" element={<AdminLayout />}>
            <Route index element={<Navigate to="/admin/system" replace />} />
            {/* Phim và người dùng quản lý trong SQLAdmin của backend (Task A8), ghi thẳng vào CSDL */}
            <Route path="system" element={<SystemPageWrapper />} />
          </Route>

          {/* Tương thích đường dẫn cũ */}
          <Route path="/system" element={<Navigate to="/admin/system" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <ToastContainer />
      </BrowserRouter>
    </UserSessionProvider>
  );
}
