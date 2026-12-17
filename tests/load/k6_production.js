import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  stages: [
    { duration: "15s", target: 10 },
    { duration: "30s", target: 25 },
    { duration: "15s", target: 0 },
  ],
  thresholds: {
    http_req_failed: ["rate<0.02"],
    http_req_duration: ["p(95)<800"],
  },
};

const BASE_URL = __ENV.BASE_URL || "http://localhost:8000";

export default function () {
  const health = http.get(`${BASE_URL}/healthz`);
  check(health, { "healthz 200": (r) => r.status === 200 });

  const ready = http.get(`${BASE_URL}/readyz`);
  check(ready, { "readyz 200 or 503": (r) => r.status === 200 || r.status === 503 });

  const authStart = http.get(`${BASE_URL}/api/v1/auth/google/start`);
  check(authStart, { "auth start 200 or 429": (r) => r.status === 200 || r.status === 429 });

  sleep(0.5);
}
