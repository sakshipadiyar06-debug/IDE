export type BrowserFamily = "chrome" | "edge" | "firefox" | "safari" | "other";

export type HardwareCapabilities = {
  browserFamily: BrowserFamily;
  isSecureContext: boolean;
  hasWebSerial: boolean;
  hasWebUsb: boolean;
  hasWebCrypto: boolean;
  directSerialSupported: boolean;
  directUsbSupported: boolean;
  statusLabel: string;
  recommendation: string;
};

type NavigatorWithHardware = Navigator & {
  serial?: unknown;
  usb?: unknown;
};

function detectBrowserFamily(ua: string): BrowserFamily {
  if (/Edg\//i.test(ua)) return "edge";
  if (/Firefox\//i.test(ua)) return "firefox";
  if (/Chrome\//i.test(ua) && !/Chromium\//i.test(ua)) return "chrome";
  if (/Safari\//i.test(ua) && !/Chrome\//i.test(ua)) return "safari";
  return "other";
}

export function detectHardwareCapabilities(): HardwareCapabilities {
  const nav = (typeof navigator === "undefined" ? {} : navigator) as NavigatorWithHardware;
  const ua = typeof navigator === "undefined" ? "" : navigator.userAgent;
  const browserFamily = detectBrowserFamily(ua);
  const isSecureContext = typeof window !== "undefined" ? Boolean(window.isSecureContext) : false;
  const hasWebSerial = typeof nav.serial === "object" && nav.serial !== null;
  const hasWebUsb = typeof nav.usb === "object" && nav.usb !== null;
  const hasWebCrypto = typeof crypto !== "undefined" && Boolean(crypto.subtle);
  const directSerialSupported = isSecureContext && hasWebSerial;
  const directUsbSupported = isSecureContext && hasWebUsb;

  let statusLabel = "Direct USB supported";
  let recommendation =
    "Use Connect Board to grant USB serial access explicitly, then open the Serial Monitor or download verified firmware.";

  if (!isSecureContext) {
    statusLabel = "HTTPS required";
    recommendation =
      "Browser USB APIs require HTTPS or http://localhost. Cloud editing, builds, and artifact downloads still work.";
  } else if (!hasWebSerial && !hasWebUsb) {
    statusLabel = "Browser USB unavailable";
    recommendation =
      browserFamily === "firefox"
        ? "Firefox does not natively support Web Serial or WebUSB. Editing, cloud builds, and firmware downloads still work—use Chrome or Edge for direct USB access, or flash downloaded binaries locally."
        : "This browser does not expose Web Serial or WebUSB. Use desktop Chrome or Edge for direct board communication, or download the compiled firmware and flash locally.";
  } else if (!hasWebSerial) {
    statusLabel = "Web Serial unavailable";
    recommendation =
      "WebUSB is available, but Web Serial is not supported in this browser. Serial monitoring requires Chrome or Edge.";
  }

  return {
    browserFamily,
    isSecureContext,
    hasWebSerial,
    hasWebUsb,
    hasWebCrypto,
    directSerialSupported,
    directUsbSupported,
    statusLabel,
    recommendation,
  };
}
