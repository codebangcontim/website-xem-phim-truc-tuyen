import React, { useEffect } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Lenis from "lenis";
import { UserSessionProvider } from "./context/UserSessionContext";
import { API_BASE_URL } from "./api/accountApi";
import UserLayout from "./layouts/UserLayout";
import ToastContainer from "./components/Toast";
import HomePage from "./pages/HomePage";
import AuthOnboardingPage from "./pages/AuthOnboardingPage";
import BrowsePage from "./pages/BrowsePage";
import MovieDetailPage from "./pages/MovieDetailPage";
import ChatAIPage from "./pages/ChatAIPage";
import ProfilePage from "./pages/ProfilePage";

/** /admin của web người xem -> chuyển sang khu quản trị SQLAdmin của backend. */
function AdminRedirect() {
  useEffect(() => {
    window.location.replace(`${API_BASE_URL}/admin`);
  }, []);
  return null;
}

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

          {/* Vào /admin ở web người xem -> chuyển thẳng sang khu quản trị backend */}
          <Route path="/admin/*" element={<AdminRedirect />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <ToastContainer />
      </BrowserRouter>
    </UserSessionProvider>
  );
}
