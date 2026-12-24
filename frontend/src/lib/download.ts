/** Hands the browser a file to save. */
export function saveFile(file: Blob, name: string) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  // Safari starts the download a moment later, so the address has to outlive the click.
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
