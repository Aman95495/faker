// A lost acknowledgement can leave an immutable artifact. Retry with a
// distinct upload name but identical source positions until acknowledged.
export function batches(upload) {
  let offset = 0, confirmed = 0, uploads = 0, closed = false;
  return {
    get confirmed() { return confirmed; },
    get closed() { return closed; },
    async flush(data, final = false) {
      if (closed || uploads >= (final ? 180 : 175)) return false;
      const end = data.lastIndexOf(10, Math.min(data.length - 1, offset + 480000)) + 1;
      const tail = final && end === data.length;
      if (end < offset || (end === offset && !tail)) return false;
      const bytes = data.subarray(offset, end);
      const count = bytes.reduce((n, byte) => n + Number(byte === 10), 0);
      const header = {first: confirmed + 1, count, final: tail};
      try {
        await upload(++uploads, Buffer.concat([Buffer.from(JSON.stringify(header)+"\n"), bytes]));
      } catch {
        console.log("Goose check: upload unconfirmed. Retaining events for retransmission.");
        return final && ++this.failures < 3;
      }
      this.failures = 0;
      offset = end;
      confirmed += count;
      closed = tail;
      return end < data.length;
    },
    failures: 0
  };
}
