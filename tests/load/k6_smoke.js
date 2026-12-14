import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  vus: 5,
  duration: "20s",
  thresholds: {
    http_req_failed: ["rate<0.01"],
    http_req_duration: ["p(95)<500"],
  },
};

const BASE_URL = __ENV.BASE_URL || "http://localhost:8000";

export default function () {
  const health = http.get(`${BASE_URL}/healthz`);
  check(health, { "healthz is 200": (r) => r.status === 200 });

  const home = http.get(`${BASE_URL}/`);
  check(home, { "home is 200": (r) => r.status === 200 });

  sleep(1);
}
