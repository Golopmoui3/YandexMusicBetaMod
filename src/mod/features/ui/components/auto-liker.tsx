import { useMemo, useState, useEffect, useRef } from "react";

import {
  getPlaylistTracks,
  getTracksInfo,
  likeTrack,
  getAccountInfo,
  getLikesAndHistory,
  updateAccountSettings,
} from "~/mod/features/utils/api";

import { ExpandableCard } from "@ui/components/ui/expandable-card";
import { Button } from "@ui/components/ui/button";
import { If } from "@ui/components/ui/if";
import { Progress } from "@ui/components/ui/progress";
import { toast } from "sonner";
import { Alert, AlertDescription } from "@ui/components/ui/alert";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@ui/components/ui/select";
import { Input } from "@ui/components/ui/input";
import { Tooltip, TooltipContent, TooltipTrigger } from "@ui/components/ui/tooltip";

import { Info, Heart } from "lucide-react";

export function AutoLiker() {
  const [isInProgress, setIsInProgress] = useState(false);
  const [progress, setProgress] = useState(0);
  const [progressStatusText, setProgressStatusText] = useState("");
  const [playlistUrl, setPlaylistUrl] = useState("");
  const operationIdRef = useRef(0);
  const stopSignal = useRef(false);

  const handleButtonClick = async () => {
    if (isInProgress) {
      stopSignal.current = true;
      return;
    }

    const operationId = ++operationIdRef.current;
    const isStopped = () => stopSignal.current || operationIdRef.current !== operationId;
    stopSignal.current = false;

    setIsInProgress(true);
    setProgress(0);
    setProgressStatusText("Получение информации о плейлисте");

    try {
      const playlistId =
        playlistUrl.match(/playlists\/([a-zA-Z0-9._-]+)/i)?.[1] ||
        playlistUrl.match(/[?&]playlistUuid=([a-zA-Z0-9._-]+)/i)?.[1] ||
        "";

      if (!playlistId) {
        toast.error("Произошла ошибка", {
          description: "Не удалось получить информацию о плейлисте",
        });
        return;
      }

      const trackIds = await getPlaylistTracks(playlistId);
      if (isStopped()) return;

      if (trackIds.isErr()) {
        toast.error("Произошла ошибка", {
          description: trackIds.error,
        });
        return;
      }

      const reversedTrackIds = [...trackIds.value].reverse();
      if (reversedTrackIds.length === 0) {
        toast.warning("В плейлисте нет треков");
        return;
      }

      const accountInfo = await getAccountInfo();
      if (isStopped()) return;

      if (accountInfo.isErr()) {
        toast.error("Произошла ошибка", {
          description: accountInfo.error,
        });
        return;
      }

      const userId = accountInfo.value.uid;
      let likedCount = 0;
      let failedCount = 0;

      for (let i = 0; i < reversedTrackIds.length; i++) {
        if (isStopped()) return;

        setProgressStatusText(`Добавление треков ${i + 1} / ${reversedTrackIds.length}`);
        setProgress((i / reversedTrackIds.length) * 100);

        const result = await likeTrack(userId, reversedTrackIds[i]!);
        if (isStopped()) return;

        if (result.isErr()) {
          failedCount++;
          toast.error("Произошла ошибка", {
            description: result.error,
          });
          continue;
        }

        likedCount++;
        await new Promise((resolve) => setTimeout(resolve, 300));
      }

      if (!isStopped()) {
        if (likedCount === 0) {
          toast.error("Не удалось перенести ни одного трека");
        } else if (failedCount > 0) {
          toast.warning(`Перенесено ${likedCount} из ${reversedTrackIds.length} треков`);
        } else {
          toast.success(`Перенесено треков: ${likedCount}`);
        }
      }
    } catch (error) {
      if (!isStopped()) {
        toast.error("Произошла ошибка", {
          description: String(error),
        });
      }
    } finally {
      if (operationIdRef.current === operationId) {
        setIsInProgress(false);
        setProgress(0);
        setProgressStatusText("");
      }
    }
  };

  const handleCopyPlaylistLink = async () => {
    const likesAndHistory = await getLikesAndHistory();

    if (likesAndHistory.isErr()) {
      return toast.error("Произошла ошибка", {
        description: likesAndHistory.error,
      });
    }

    if (!likesAndHistory.value.favorites?.playlistUuid) {
      return toast.error("Произошла ошибка", {
        description: "Не удалось получить информацию о плейлисте",
      });
    }

    const updateVisabilityResult = await updateAccountSettings("userMusicVisibility", "PUBLIC");

    if (updateVisabilityResult.isErr()) {
      return toast.error("Произошла ошибка", {
        description: updateVisabilityResult.error,
      });
    }

    const link = `https://music.yandex.ru/playlists/${likesAndHistory.value.favorites.playlistUuid}`;
    try {
      await navigator.clipboard.writeText(link);
      toast.success("Ссылка скопирована", {
        description: "Ссылка на плейлист скопирована в буфер обмена",
      });
    } catch (error) {
      toast.error("Не удалось скопировать ссылку", {
        description: String(error),
      });
    }
  };

  return (
    <ExpandableCard title="Перенести треки из плейлиста" icon={<Heart className="h-4 w-4" />} opened={false}>
      <div className="flex flex-col gap-5 pt-2 px-3">
        <Alert variant="default" className="cursor-default">
          <Info />
          <div className="text-sm text-muted-foreground">
            Мод поставит лайки под каждым треком в плейлисте, это нужно для переноса музыки с другого аккаунта
          </div>
        </Alert>

        <If condition={isInProgress}>
          <div className="flex flex-col gap-3">
            <span className="text-sm text-foreground text-center">{progressStatusText}</span>
            <Progress value={progress} />
          </div>
        </If>

        <div className="flex gap-4 items-center justify-center">
          <Input
            type="text"
            value={playlistUrl}
            onChange={(e) => setPlaylistUrl(e.target.value)}
            disabled={isInProgress}
            className="flex-1 text-sm cursor-default w-full"
            placeholder="Ссылка на плейлист"
          />
        </div>

        <Button variant="default" className="w-full" onClick={handleButtonClick} disabled={playlistUrl.length === 0}>
          {isInProgress ? "Стоп" : "Перенести треки"}
        </Button>

        <div className="w-full my-2 border-b border-border" />

        <Button variant="default" className="w-full" onClick={handleCopyPlaylistLink}>
          Ссылка на Мою коллекцию
        </Button>
      </div>
    </ExpandableCard>
  );
}
