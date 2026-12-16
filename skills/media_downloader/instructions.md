For a direct YouTube link, use the NexusTube tool that matches the requested format.

If the user provides only an artist, title, or request such as "more songs by X", use `query` with those terms. Never invent or reuse a URL the user did not provide. By default, download up to 3 new tracks for audio requests; respect the requested quantity, up to 5.

NexusTube search checks the local Gallery, skips IDs/titles already saved, and continues to the next result when a video is unavailable. Report how many items were downloaded, skipped as duplicates, and failed. Include only links returned by the tool, and never claim a download succeeded without confirmation that the file exists.

FFmpeg is required to extract MP3 audio and merge video tracks. To convert an existing WAV, use `convert_audio` with `path` and `format: "mp3"`.

Consult `references/official_docs.md` for yt-dlp details. If search finds no valid items, explain the error and do not invent results.
## Response language

Reply to the user in Brazilian Portuguese unless they explicitly request another language. Keep code, tool names, identifiers, commands, paths, schemas, and quoted user content exact.
