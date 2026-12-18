const platform = process.env.PROBIOFIT_PLATFORM;
module.exports = {
  appId: "dev.probiofit.app",
  appName: "ProBio Fit",
  webDir: ["ios", "android"].includes(platform)
    ? `../dist/channels/${platform}`
    : "select-platform-via-npm-sync",
};
