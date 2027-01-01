import React, { useEffect } from "react";
import {
  BrowserRouter,
  Navigate,
  Route,
  Routes,
  useLocation,
} from "react-router-dom";
import Lenis from "lenis";
import { UserSessionProvider } from "./context/UserSessionContext";
import UserLayout from "./layouts/UserLayout";
import ToastContainer from "./components/Toast";
import HomePage from "./pages/HomePage";
import AuthOnboardingPage from "./pages/AuthOnboardingPage";
import MovieDetailPage from "./pages/MovieDetailPage";
import ChatAIPage from "./pages/ChatAIPage";
import ProfilePage from "./pages/ProfilePage";

// Trang quản trị thật nằm ở backend SQLAdmin (`/admin`), không còn admin React.
const BACKEND_ADMIN_URL = `${
  (import.meta.env?.VITE_API_BASE_URL || "http://localhost:8000").replace(
    /\/+$/,
    ""
  )
}/admin`;

// Đường dẫn cũ của admin React -> trang tương ứng ở SQLAdmin
const BACKEND_ADMIN_PATHS = {
  "/admin": BACKEND_ADMIN_URL,
  "/admin/movies": `${BACKEND_ADMIN_URL}/movie/list`,
  "/admin/users": `${BACKEND_ADMIN_URL}/user/list`,
  "/admin/system": `${BACKEND_ADMIN_URL}/retrain`,
};

function BackendAdminRedirect() {
  const location = useLocation();
  const target = BACKEND_ADMIN_PATHS[location.pathname] || BACKEND_ADMIN_URL;

  useEffect(() => {
    window.location.replace(target);
  }, [target]);

  return (
    <div style={{ padding: 32, textAlign: "center", color: "#ffffff" }}>
      Đang chuyển sang trang quản trị CineMatch...{" "}
      <a href={target} style={{ color: "#e50914" }}>
        Mở trang quản trị
      </a>
    </div>
  );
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
            <Route path="/movie/:id" element={<MovieDetailPage />} />
            <Route path="/chat" element={<ChatAIPage />} />
            <Route path="/me/profile" element={<ProfilePage />} />
            <Route path="/profile" element={<ProfilePage />} />
          </Route>

          {/* Chuyển hướng sang khu quản trị thật ở backend (SQLAdmin) */}
          <Route path="/admin" element={<BackendAdminRedirect />} />
          <Route path="/admin/*" element={<BackendAdminRedirect />} />

          {/* Tương thích đường dẫn cũ */}
          <Route path="/system" element={<Navigate to="/admin/system" replace />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
        <ToastContainer />
      </BrowserRouter>
    </UserSessionProvider>
  );
}
