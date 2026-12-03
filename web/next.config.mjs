const API_URL = process.env.BLOOM_API_URL || "http://localhost:8000";

/** @type {import('next').NextConfig} */
const nextConfig = {
  // The browser calls /api/*, and Next forwards it to the FastAPI backend,
  // so the API needs no CORS setup.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API_URL}/:path*` }];
  },
};

export default nextConfig;
