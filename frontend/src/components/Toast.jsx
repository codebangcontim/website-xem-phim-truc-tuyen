import React from "react";
import { CheckCircle2 } from "lucide-react";
import { useUserSession } from "../context/UserSessionContext";

export default function ToastContainer() {
  const { toasts } = useUserSession();
  if (!toasts.length) return null;

  return (
    <div className="nf-toast-wrap" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className="nf-toast">
          <CheckCircle2 size={18} color="#46d369" />
          <span>{t.message}</span>
        </div>
      ))}
    </div>
  );
}
