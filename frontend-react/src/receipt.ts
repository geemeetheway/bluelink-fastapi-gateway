const MAX_SIDE = 1600;

/**
 * Prépare un reçu à envoyer. Une photo est réduite et refaite : plus légère, et sans
 * les renseignements cachés du téléphone, dont l'endroit où elle a été prise.
 */
export async function prepareReceipt(file: File): Promise<Blob> {
  if (file.type === "application/pdf") return file;
  let image: ImageBitmap;
  try {
    image = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new Error("Cette image ne peut pas être lue. Essaie une photo JPEG ou un PDF.");
  }
  const scale = Math.min(1, MAX_SIDE / Math.max(image.width, image.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  canvas.getContext("2d")!.drawImage(image, 0, 0, canvas.width, canvas.height);
  image.close();
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) =>
        blob ? resolve(blob) : reject(new Error("La photo n'a pas pu être préparée.")),
      "image/jpeg",
      0.8,
    );
  });
}
