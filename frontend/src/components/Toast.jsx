import React from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { useUserSession } from "../context/UserSessionContext";

export default function ToastContainer() {
  const { toasts } = useUserSession();
  if (!toasts.length) return null;

  return (
    <div className="nf-toast-wrap" role="status" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} className="nf-toast">
          {t.type === "error" ? (
            <AlertCircle size={18} color="#ff7a80" aria-hidden="true" />
          ) : (
            <CheckCircle2 size={18} color="#46d369" aria-hidden="true" />
          )}
          <span>{t.message}</span>
        </div>
      ))}
    </div>
  );
}
