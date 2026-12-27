import { defineRailway, project, service, volume } from "railway/iac";
// BriefReady AI — Railway infrastructure as code (generated from railway.toml, then corrected to
// declare the persistent volume so a plan/apply never detaches it).
// This repository manages only its own resources in the environment.
export const partial = "briefready-ai";

export default defineRailway(() => {
  // Existing persistent volume holding the SQLite database (/app/data/briefready.db).
  const data = volume("briefready-ai-volume", { region: "asia-southeast1-eqsg3a", sizeMB: 500 });

  const briefreadyAi = service("briefready-ai", {
    build: { buildEnvironment: "V3", builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    healthcheck: "/api/health",
    healthcheckTimeout: 120,
    replicas: { "asia-southeast1-eqsg3a": 1 },
    deploy: { restartPolicyType: "ON_FAILURE", restartPolicyMaxRetries: 5, sleepApplication: true },
    volumeMounts: { "/app/data": data },
  });

  return project("briefready-ai", {
    variables: { managed: false },
    resources: [briefreadyAi],
  });
});
