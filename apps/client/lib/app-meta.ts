import pkg from "../package.json";

const repoUrl = pkg.repository.url;

/** Application identity and repository links sourced from apps/client/package.json. */
export const APP_META = {
  name: pkg.displayName,
  version: pkg.version,
  repoUrl,
  repoLabel: repoUrl.replace(/^https?:\/\//, ""),
  supportUrl: pkg.bugs.url,
  releasesUrl: pkg.links.releases,
  discussionsUrl: pkg.links.discussions,
} as const;
