⚙️ gitops-demo-app — CI Repository

The application and continuous integration layer of the GitOps pipeline. Every commit to main triggers a Jenkins pipeline that tests, scans, builds, signs, and pushes a verified Docker image to Amazon ECR. This repository never touches the cluster — that boundary is intentional and enforced.


📐 CI Architecture
Show Image

🔗 Related Repositories
RepoPurposegitops-demo-app (this repo)Application code + Jenkins CI pipelinegitops-demo-deployK8s manifests + ArgoCD + Terraform

📑 Table of Contents

Repository Purpose
Repository Structure
The Application
Pipeline Overview
Stage Decisions
Image Tagging Strategy
Security Philosophy
Secrets Management
Best Practices
Tool Decisions & Tradeoffs
Alternative Tools
Handoff to CD


🎯 Repository Purpose
This repository has one responsibility: take application source code and produce a verified, signed, immutable Docker image in Amazon ECR.
It does not deploy anything. It does not communicate with Kubernetes. It has no knowledge of environments, namespaces, or cluster state. The moment a signed image lands in ECR, this repository's job is complete and the CD repository takes over.
This strict boundary is a deliberate architectural decision. CI failures stay in CI — they cannot cause deployment incidents. The deploy repository's Git history stays clean, containing only image tag updates rather than noise from every code commit. Access control is also simpler: developers need write access here, not to the deploy repository where production manifests live.

📁 Repository Structure
gitops-demo-app/
├── app/                         # Application source code
│   ├── main.py
│   ├── api/
│   └── utils/
├── tests/
│   ├── unit/
│   └── integration/
├── Dockerfile                   # Multi-stage production image
├── Jenkinsfile                  # Pipeline definition
├── requirements.txt             # Production dependencies
├── requirements-dev.txt         # Test and tooling dependencies
├── sonar-project.properties     # SonarQube configuration
├── .trivyignore                 # Documented scan exceptions
├── ci-architecture.svg
└── README.md

🐍 The Application
The application is a Python REST API that serves as the demo workload for this pipeline. Its complexity is intentionally minimal — the value of this project is in the pipeline and deployment infrastructure, not the application itself.
It exposes a health endpoint, a version endpoint that reports the exact git SHA it was built from, and a Prometheus metrics endpoint. The version endpoint is particularly useful in practice — it makes it trivially verifiable which commit is running in any environment at any time.
The application emits structured JSON logs to stdout rather than to files. This is a container-native logging pattern — a log aggregator (Fluent Bit in this setup) reads from stdout and ships to CloudWatch. No log file management, no volume mounts for logs, no log rotation to configure.

🔄 Pipeline Overview
The pipeline moves through five sequential stages. The ordering is intentional — cheaper operations run first so expensive ones are never reached if something is already wrong.
The full flow is: code checkout → parallel testing → parallel security scanning → Docker build → image signing and push to ECR. If any stage fails, the pipeline aborts immediately. The image is never built if tests fail. The image is never pushed if scanning finds critical vulnerabilities. Nothing broken can reach ECR, and nothing that reaches ECR can reach the cluster without a valid signature.

🔍 Stage Decisions
Stage 1 — Checkout
Beyond pulling the code, this stage sets the image tag to the short git SHA of the commit. This tag travels through every subsequent stage and becomes the identifier for the final image in ECR. It is the thread that connects a running container back to an exact commit.

Stage 2 — Test
Unit tests, integration tests, and linting run in parallel to minimize pipeline duration. A code coverage gate is enforced — if coverage drops below the defined threshold, the pipeline fails. This is not bureaucracy; it is a forcing function that keeps the codebase testable.
SonarQube runs static analysis in this stage and posts results back to the pull request. It tracks code quality trends over time rather than just pass/fail on individual runs, which makes degradation visible before it becomes a problem.

Stage 3 — Security Scan
Two vulnerability scanners run in parallel deliberately. Trivy and Snyk use different databases and different detection methodologies. Running both reduces the probability of a known vulnerability slipping through a gap in either database. This is defense in depth applied to the supply chain.
A secrets scanner also runs here. The most common way credentials end up in source code is accidentally — a developer tests something locally, forgets to remove it, and commits. Catching this in CI rather than in a security audit is significantly less painful.
Critical severity findings fail the pipeline hard. High severity findings are flagged and archived but do not block the build — they surface for review without stopping delivery entirely. This threshold is a deliberate tradeoff between security and delivery velocity.

Stage 4 — Docker Build
The image is built using a multi-stage Dockerfile. The builder stage installs all dependencies and build tooling. The production stage copies only the compiled application — not pip, not build tools, not any of the machinery used to produce the artifact. The result is a significantly smaller image with a materially reduced attack surface.
The base image is python:3.11-slim rather than Alpine. Alpine uses musl libc instead of glibc, which causes subtle compatibility issues with some Python packages compiled against glibc. Slim gives a small image without those compatibility risks.
Build cache is pulled from ECR before building. Without this, every pipeline run rebuilds every layer from scratch. With it, only changed layers are rebuilt. On a typical application change, this saves the majority of the build time.
Stage 5 — Sign and Push
The image is signed with Cosign before it is pushed to ECR. The signature is stored in ECR alongside the image. When ArgoCD attempts to deploy this image to the cluster, an admission policy verifies the signature. An image without a valid signature from this pipeline is rejected at the Kubernetes admission layer — it cannot be scheduled regardless of what the manifest says.
ECR is configured with immutable image tags. Once an image is pushed with a given tag, that tag cannot be overwritten. This closes the vector where a supply chain attack replaces a legitimate image with a malicious one under the same tag.

🏷️ Image Tagging Strategy
Images are tagged exclusively with the short git SHA of the commit that produced them. The latest tag is never used anywhere in this pipeline.
The reason is traceability. When an incident occurs and you need to know exactly what code is running in production, myapp:latest tells you nothing. myapp:a3f2c1b tells you the exact commit, which links to the exact PR, the exact author, the exact code change, and the exact test and scan results from the pipeline run that produced it.
Immutable tags in ECR enforce this further — once pushed, an image tag is permanent and cannot be replaced.

🔐 Security Philosophy
Security in this pipeline operates on the principle of shifting left — finding and blocking problems as early as possible, before they have the opportunity to become production incidents.
The ordering of stages reflects this. Tests before build, scanning before push. The cost of a test failure caught in Stage 2 is seconds of CI time. The cost of a vulnerability discovered in a running production container is an incident, a hotfix, an emergency deploy, and potentially a breach disclosure.
The pipeline also operates on the principle that no stage should trust the output of a previous stage blindly. The security scan runs against the same code the build will use. The signing step produces a cryptographic proof that the image came from this pipeline. The cluster admission policy enforces that proof at deploy time.

🔑 Secrets Management
No secrets exist in this repository, in the Jenkinsfile, or in any environment variable baked into the image.
Jenkins authenticates to AWS via IRSA — IAM Roles for Service Accounts. The Jenkins agent pod is assigned an IAM role that grants ECR push permissions. AWS issues temporary credentials via STS at runtime. There are no static AWS access keys anywhere.
All other secrets — SonarQube token, Snyk token, Slack webhook, Cosign signing key — are stored in HashiCorp Vault. The Jenkins Vault plugin retrieves them at pipeline runtime and injects them only for the duration of the stage that needs them. They are never logged, never stored, and never persist beyond the stage execution.

✅ Best Practices
Fail fast and fail loud. The pipeline is ordered so the cheapest checks run first. When something fails, Slack is notified immediately with a link to the failing build. Nobody should discover a broken build by attempting a deploy.
Parallel where possible. Test stages and scan stages run in parallel. This keeps the pipeline fast without skipping steps. A slow pipeline gets worked around — developers push less frequently or batch commits. That is worse than the problem it was trying to solve.
Every build is fully traceable. The git SHA tag, archived scan reports, and the Cosign signature together create a complete audit trail for every image. You can answer exactly what code it contains, whether it passed security scanning, and that it came from this pipeline and no other.
The production image contains only what runs. Build tools, test dependencies, and package managers do not belong in a production container. Multi-stage builds enforce this structurally rather than relying on discipline.
Credentials rotate automatically. IRSA credentials are temporary and renewed by AWS automatically. Vault secrets can be rotated without touching the pipeline. No credential in this system is permanent or static.

⚖️ Tool Decisions & Tradeoffs
Jenkins over GitHub Actions
Jenkins runs inside the EKS cluster as a pod agent. This gives it native AWS authentication via IRSA without credential sharing, direct access to cluster resources, and full control over the build environment. For a pipeline that needs tight AWS integration and runs inside the same infrastructure it serves, this is the right fit.

The tradeoff is operational overhead. Jenkins requires managing the controller, agent images, and plugin lifecycle. GitHub Actions has zero infrastructure to manage and a significantly lower barrier to entry. For a small team starting out, GitHub Actions is the pragmatic choice. The pipeline logic maps almost directly between the two systems, so migrating later is straightforward.

Trivy and Snyk together rather than one or the other
Running a single scanner is a single point of failure for vulnerability detection. Trivy and Snyk maintain different databases and flag different findings. The overlap provides confidence; the differences provide coverage. The cost is a slightly longer scan stage, which is acceptable given both scanners run in parallel.

Trivy alone is the most common choice for simplicity. Snyk alone suits teams already on the Snyk platform who want license scanning and automated fix PRs. Running both is the more thorough approach.
SonarQube over Semgrep or Bandit
SonarQube provides persistent quality trend tracking rather than just pass/fail on individual runs. Seeing that a code smell count has increased across the last ten builds is more actionable than knowing the current build passed. The quality gate integration also allows blocking PRs on quality regression, not just security issues.

The tradeoff is infrastructure. SonarQube is a stateful service requiring its own deployment and storage. Semgrep is faster to set up, fully open source, requires no persistent state, and has excellent custom rule support. For a team that wants to minimize infrastructure, Semgrep is the better choice.

Cosign over Notary v2
Cosign is the Sigstore project's signing tool and is becoming the de facto standard for container signing in the cloud-native ecosystem. It has first-class support in ArgoCD, Kyverno, and most admission controllers. The keyless signing mode via OIDC is a significantly simpler operational model than managing long-lived signing keys.

Notary v2 is the OCI specification standard and is natively supported in Docker and most registries. It is the safer bet for long-term compatibility. Cosign's ecosystem momentum makes it the practical choice today.
Multi-stage Dockerfile over single-stage

A single-stage build is simpler to write. The problem is that everything used to build the application — pip, compilers, cached packages — ends up in the image that runs in production. This is unnecessary weight and unnecessary attack surface. Multi-stage builds enforce a clean separation between build-time and runtime dependencies structurally, not just in practice.

🔄 Alternative Tools
ComponentThis ProjectAlternativesCI SystemJenkinsGitHub Actions, GitLab CI, CircleCI, TektonVulnerability ScannerTrivy + SnykGrype, Clair, Docker ScoutStatic AnalysisSonarQubeSemgrep, CodeClimate, BanditImage SigningCosignNotary v2, Docker Content TrustSecrets Detectiondetect-secretstruffleHog, gitleaksContainer RegistryAmazon ECRGHCR, Docker Hub, JFrog ArtifactoryBase Imagepython:3.11-slimdistroless, Alpine, Chainguard

📤 Handoff to CD
When this pipeline completes successfully, a signed, scanned, immutable image exists in ECR tagged with the git SHA. That is the only output this repository produces.
ArgoCD Image Updater in the gitops-demo-deploy repository watches the ECR repository. When it detects a new image tag, it updates the relevant Kustomize overlay in the deploy repository and commits the change. ArgoCD picks up that commit and reconciles the cluster. No further action is required from this pipeline or from any human.

Part of the GitOps CI/CD Pipeline project.
CI: Jenkins + ECR + Cosign | CD: ArgoCD + EKS + Argo Rollouts | Infra: Terraform + Vault