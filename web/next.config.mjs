const API_URL = process.env.BLOOM_API_URL || "http://localhost:8000";

/** @type {import('next').NextConfig} */
const nextConfig = {
  experimental: {
    // Forwarded API calls time out after 30s by default, but the first search
    // in a new area can take up to ~45s while the API asks OpenStreetMap
    // (api/app/discovery.py, OVERPASS_TOTAL_BUDGET_S). Stay above that.
    proxyTimeout: 70_000,
  },
  // The browser calls /api/*, and Next forwards it to the FastAPI backend,
  // so the API needs no CORS setup.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
};

export default nextConfig;
