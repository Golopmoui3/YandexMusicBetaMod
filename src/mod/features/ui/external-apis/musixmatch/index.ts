import axios, { type AxiosInstance } from "axios";
import { Result, err, ok } from "neverthrow";
import { signRequestUrl } from "./utils";
import { type Lyrics, type Subtitle, type Track, type AllMetaResponse } from "./models";
import { Md5 } from "ts-md5";

const MUSIXMATCH_API_URL = "https://apic.musixmatch.com/ws/1.1/";

const baseApiParams = {
  app_id: "android-player-v1.0",
  country: "ru",
  format: "json",
};

interface MusixmatchApiConfig {
  usertoken?: string;
  cookie?: string;
}

class MusixmatchApi {
  private readonly client: AxiosInstance;
  private readonly usertoken: string;
  private readonly cookie: string;

  constructor(config: MusixmatchApiConfig = {}) {
    this.usertoken = config.usertoken ?? "250721b994519ea801e6582aeb61c797d5cecb501ed93b6c22e42d";
    this.cookie =
      config.cookie ??
      `x-mxm-token-guid=${Array.from({ length: 16 }, () => Math.floor(Math.random() * 16).toString(16)).join("")}; mxm-encrypted-token=; x-mxm-user-id=mxm:${Md5.hashStr(Math.random().toString())}`;

    this.client = axios.create({
      baseURL: MUSIXMATCH_API_URL,
      headers: {
        "x-mxm-endpoint": "default",
      },
    });
  }

  async getAllMetaRequest(trackName: string, artistName: string, duration?: number): Promise<Result<any, string>> {
    try {
      const baseParams = {
        ...baseApiParams,
        usertoken: this.usertoken,
        q_track: trackName,
        q_artist: artistName,
        tags: "scrobbling,notifications",
        f_subtitle_length_max_deviation: "1",
        subtitle_format: "dfxp",
        page_size: "1",
        optional_calls: "track.richsync,crowd.track.actions",
        scrobbling_package: "ru.yandex.music",
        language_iso_code: "1",
        part: "lyrics_crowd,user,lyrics_vote,lyrics_poll,track_lyrics_translation_status,lyrics_verified_by,labels,track_structure",
      };

      // Add duration-related parameters if duration is provided
      if (duration !== undefined) {
        Object.assign(baseParams, {
          f_subtitle_length: duration.toString(),
          q_duration: duration.toString(),
        });
      }

      const params = new URLSearchParams(baseParams);
      const url = `macro.subtitles.get?${params.toString()}`;
      const signedUrlResult = await signRequestUrl(url);

      if (signedUrlResult.isErr()) {
        return err(signedUrlResult.error.message);
      }

      const config = {
        method: "GET" as const,
        url: `${MUSIXMATCH_API_URL}${signedUrlResult.value}`,
        headers: {
          "accept-encoding": "gzip",
          "x-mxm-endpoint": "background",
          Cookie: this.cookie,
        },
      };

      return ok(config);
    } catch (error: any) {
      return err(error.message);
    }
  }

  async getAllMeta(trackName: string, artistName: string, duration?: number): Promise<Result<AllMetaResponse, string>> {
    try {
      const baseParams = {
        ...baseApiParams,
        usertoken: this.usertoken,
        q_track: trackName,
        q_artist: artistName,
        tags: "scrobbling,notifications",
        f_subtitle_length_max_deviation: "1",
        subtitle_format: "dfxp",
        page_size: "1",
        optional_calls: "track.richsync,crowd.track.actions",
        scrobbling_package: "ru.yandex.music",
        language_iso_code: "1",
        part: "lyrics_crowd,user,lyrics_vote,lyrics_poll,track_lyrics_translation_status,lyrics_verified_by,labels,track_structure",
      };

      // Add duration-related parameters if duration is provided
      if (duration !== undefined) {
        Object.assign(baseParams, {
          f_subtitle_length: duration.toString(),
          q_duration: duration.toString(),
        });
      }

      const params = new URLSearchParams(baseParams);
      const url = `macro.subtitles.get?${params.toString()}`;
      const signedUrlResult = await signRequestUrl(url);

      if (signedUrlResult.isErr()) {
        return err(signedUrlResult.error.message);
      }

      const response = await this.client.get(signedUrlResult.value, {
        headers: {
          "x-mxm-endpoint": "background",
        },
      });

      const message = response.data?.message;
      const statusCode = message?.header?.status_code;
      if (statusCode !== 200) {
        return err(
          typeof message?.body === "string"
            ? message.body
            : `Musixmatch API error (status ${statusCode ?? "unknown"})`,
        );
      }

      const macroCalls = message?.body?.macro_calls;
      if (macroCalls && typeof macroCalls === "object") {
        const callStatuses = Object.values(macroCalls)
          .map((call: any) => call?.message?.header?.status_code)
          .filter((code): code is number => typeof code === "number");
        if (callStatuses.length > 0 && callStatuses.every((code) => code !== 200)) {
          return err(`Musixmatch macro calls failed (statuses: ${callStatuses.join(", ")})`);
        }
      }

      return ok(message.body as AllMetaResponse);
    } catch (error: any) {
      return err(error.message);
    }
  }
}

export const musixmatchApi = new MusixmatchApi();
