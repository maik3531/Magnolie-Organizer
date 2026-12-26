// Build input only. These relative vendor files exist only in the private staging tree.
import { parquetMetadata } from "./vendor/hyparquet/src/metadata.js";
import { parquetReadObjects } from "./vendor/hyparquet/src/read.js";
import { Decompress } from "./vendor/fzstd/esm/index.mjs";
import { portPlaceWorker } from "../place-worker.mjs";
import { portPlaceDecoder } from "../place-decoder.mjs";
import portPlaceReader from "../place-reader.js";
import portPlaceProvider from "../place-provider.js";
import portGermanLocalityResolver from "../german-locality.js";

const decoder = portPlaceDecoder({
  hyparquet: { parquetMetadata, parquetReadObjects },
  fzstd: { Decompress }
});
portPlaceWorker(self, { portPlaceReader, portPlaceProvider, portGermanLocalityResolver, decoder });
