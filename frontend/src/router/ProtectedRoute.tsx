import { Navigate, useLocation } from "react-router-dom";

import { getAuthToken, useAuth } from "@/store/auth";
import { loginPathWithRedirect } from "@/lib/redirect";

export default function ProtectedRoute({
  children,
}: {
  children: React.ReactNode;
}) {
  const storeToken = useAuth((s) => s.token);
  const location = useLocation();
  const token = storeToken ?? getAuthToken();

  if (!token) {
    const from = `${location.pathname}${location.search}${location.hash}`;
    return <Navigate to={loginPathWithRedirect(from)} replace />;
  }

  return children;
}