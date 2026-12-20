# Known gaps

Things this project does not do yet, written down so nobody discovers them in front of a client.

## 1. The deploy is not gated on CI

**What happens.** A push to the deployment branch builds and deploys on Vercel whether or not the
GitHub Actions run for that commit passes. The two systems watch the same branch independently, so a
red CI run and a green deployment can sit on the same commit. It has already happened here: the
staging build for commit `6bf7de3` deployed and answered `/api/health` with 200 while its CI run was
failing on a Postgres-only test.

**Why it matters.** The status page reads numbers from CI and the app reads code from the deployment.
When they disagree, the page can show green numbers for a build that never passed its tests. The rule
that keeps this honest until it is fixed: *a red CI run on the commit that is deployed means that row
is not done, whatever the page says.*

**Option A, keep Vercel deploying, make it check first.** Put the check in the project's Ignored Build
Step, which already runs on every build. Instead of only grepping the commit message, the command
asks GitHub for the check status of the commit being built and exits 0 (skip) while it is not green:

    status=$(curl -s -H "Authorization: Bearer $GH_TOKEN" \
      "https://api.github.com/repos/OWNER/REPO/commits/$VERCEL_GIT_COMMIT_REF/check-runs" \
      | grep -c '"conclusion":"success"')
    [ "$status" -gt 0 ] || exit 0

Cost: one secret per project, one command per project, and a build that waits on a run that may still
be in progress, which means a push can produce no deployment at all until someone re-runs it. That
last part is the real risk: a skipped build looks exactly like a broken one from the outside.

**Option B, deploy only from CI.** Turn the Vercel git integration off and let the workflow deploy
with `vercel deploy --prebuilt --prod` after the tests pass. This is the clean shape: one system
decides, the deployment cannot exist without a green run. Cost: the workflow now needs a Vercel token,
every project's workflow changes, and a mistake in the workflow stops all deploys rather than one.

**Why it waits.** Both options change how deployment is triggered across every project, three days
before a deadline. A gate that is wrong blocks every deploy, which is worse than a red CI that still
deploys, and it is not the kind of change to make at two in the morning. Option B is the one to build
after 23 December, with Option A as the interim only if a specific project needs it sooner.
