// SPDX-License-Identifier: Apache-2.0
// One of post.ts's lanes: the first message is where to connect, the rest
// are frames, each handed back once the other end has it.
const here = self as unknown as {
  onmessage: ((e: MessageEvent<string | ArrayBuffer>) => void) | null;
  postMessage: (m: unknown, t?: Transferable[]) => void;
};
const waiting: ArrayBuffer[] = [];
let ws: WebSocket;

here.onmessage = (e) => {
  if (typeof e.data === "string") {
    ws = new WebSocket(e.data);
    ws.onopen = () => {
      here.postMessage("open");
    };
    ws.onclose = () => {
      here.postMessage("closed");
    };
    ws.onmessage = () => {
      const b = waiting.shift();
      if (b) here.postMessage(b, [b]);
    };
    return;
  }
  waiting.push(e.data);
  ws.send(e.data);
};
