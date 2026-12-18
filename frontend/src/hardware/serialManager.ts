export const COMMON_BAUD_RATES = [9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600] as const;

export type SerialPortInfoSummary = {
  usbVendorId?: number;
  usbProductId?: number;
  label: string;
};

type MinimalSerialPort = {
  open: (options: { baudRate: number }) => Promise<void>;
  close: () => Promise<void>;
  readable: ReadableStream<Uint8Array> | null;
  writable: WritableStream<Uint8Array> | null;
  getInfo: () => { usbVendorId?: number; usbProductId?: number };
};

type NavigatorSerial = {
  requestPort: () => Promise<MinimalSerialPort>;
};

export type SerialCallbacks = {
  onData: (chunk: string) => void;
  onStatus: (connected: boolean, info: SerialPortInfoSummary | null, message?: string) => void;
  onError: (message: string) => void;
};

function formatPortLabel(info: { usbVendorId?: number; usbProductId?: number }): SerialPortInfoSummary {
  const vid = info.usbVendorId !== undefined ? `0x${info.usbVendorId.toString(16).padStart(4, "0")}` : undefined;
  const pid = info.usbProductId !== undefined ? `0x${info.usbProductId.toString(16).padStart(4, "0")}` : undefined;
  const label = vid && pid ? `USB Serial (${vid}:${pid})` : "Connected USB Serial Device";
  return { usbVendorId: info.usbVendorId, usbProductId: info.usbProductId, label };
}

export class WebSerialSession {
  private port: MinimalSerialPort | null = null;
  private reader: ReadableStreamDefaultReader<Uint8Array> | null = null;
  private reading = false;
  private encoder = new TextEncoder();
  private decoder = new TextDecoder();

  get isConnected(): boolean {
    return this.port !== null && this.reading;
  }

  static isSupported(): boolean {
    return typeof window !== "undefined"
      && window.isSecureContext
      && typeof (navigator as Navigator & { serial?: NavigatorSerial }).serial === "object";
  }

  async connect(baudRate: number, callbacks: SerialCallbacks): Promise<boolean> {
    if (!WebSerialSession.isSupported()) {
      callbacks.onError("Web Serial is not supported in this browser or context. Use Chrome/Edge over HTTPS or localhost.");
      return false;
    }
    if (this.port) {
      await this.disconnect(callbacks);
    }

    const serial = (navigator as Navigator & { serial: NavigatorSerial }).serial;
    let selectedPort: MinimalSerialPort;
    try {
      // Must be triggered from an explicit user gesture.
      selectedPort = await serial.requestPort();
    } catch (error) {
      const name = error instanceof DOMException ? error.name : "";
      if (name === "NotFoundError") {
        callbacks.onStatus(false, null, "Port selection cancelled.");
      } else {
        callbacks.onError(error instanceof Error ? error.message : "Could not request a serial port.");
      }
      return false;
    }

    try {
      await selectedPort.open({ baudRate });
    } catch (error) {
      callbacks.onError(error instanceof Error ? error.message : "Could not open the selected serial port.");
      return false;
    }

    this.port = selectedPort;
    this.reading = true;
    const info = formatPortLabel(selectedPort.getInfo());
    callbacks.onStatus(true, info, `Connected at ${baudRate} baud.`);
    void this.readLoop(selectedPort, callbacks);
    return true;
  }

  private async readLoop(port: MinimalSerialPort, callbacks: SerialCallbacks): Promise<void> {
    if (!port.readable) {
      callbacks.onError("The selected serial device did not expose a readable stream.");
      await this.disconnect(callbacks);
      return;
    }
    this.reader = port.readable.getReader();
    try {
      while (this.reading) {
        const { value, done } = await this.reader.read();
        if (done) break;
        if (value && value.length > 0) {
          callbacks.onData(this.decoder.decode(value, { stream: true }));
        }
      }
    } catch (error) {
      if (this.reading) {
        callbacks.onError(error instanceof Error ? error.message : "Serial device disconnected.");
      }
    } finally {
      try {
        this.reader?.releaseLock();
      } catch {
        // Already released.
      }
      this.reader = null;
      if (this.reading) {
        await this.disconnect(callbacks, "Serial device disconnected.");
      }
    }
  }

  async send(text: string): Promise<void> {
    if (!this.port || !this.port.writable) {
      throw new Error("Connect a serial device before sending data.");
    }
    const writer = this.port.writable.getWriter();
    try {
      await writer.write(this.encoder.encode(text));
    } finally {
      writer.releaseLock();
    }
  }

  async disconnect(callbacks?: SerialCallbacks, reason = "Disconnected."): Promise<void> {
    this.reading = false;
    const activeReader = this.reader;
    this.reader = null;
    if (activeReader) {
      try {
        await activeReader.cancel();
      } catch {
        // Ignore cancel failures during disconnect.
      }
    }
    const activePort = this.port;
    this.port = null;
    if (activePort) {
      try {
        await activePort.close();
      } catch {
        // Port may already be physically unplugged.
      }
    }
    callbacks?.onStatus(false, null, reason);
  }
}
