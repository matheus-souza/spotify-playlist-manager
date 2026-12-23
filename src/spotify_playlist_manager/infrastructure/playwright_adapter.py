from playwright.async_api import Browser, Page, async_playwright

SELECTORS = {
    "more_options": "//button[@data-testid='more-button' and (contains(@aria-label, 'Mais opções para') or contains(@aria-label, 'More options for'))]",
    "add_to_playlist": "//div[@role='menuitem' and (contains(., 'Adicionar à playlist') or contains(., 'Add to playlist'))]",
    "playlist_search": "//input[contains(@placeholder, 'Procurar uma playlist') or contains(@placeholder, 'Find a playlist')]",
    "playlist_search_fallback": "//input[contains(@class, 'i8nXoByFAlBVnQwc9hkz')]",
    "playlist_rows": "//*[@data-encore-id='menuRow']",
    "success_toast": "//*[contains(text(), 'Adicionada à') or contains(text(), 'Adicionado à') or contains(text(), 'Adicionada a') or contains(text(), 'Adicionado a') or contains(text(), 'Added to')]",
    "already_added": "//div[@role='dialog']//*[contains(text(), 'Já adicionado') or contains(text(), 'já está na sua playlist') or contains(text(), 'Already added')]",
}


class SpotifyWebPlayer:
    def __init__(self, debugging_port: int):
        self.debugging_port = debugging_port
        self._playwright = None
        self.browser: Browser | None = None
        self.page: Page | None = None
        self.connected = False
        self.last_error: str | None = None

    async def connect(self) -> None:
        if self.connected:
            return
        self._playwright = await async_playwright().start()
        endpoint = f"http://127.0.0.1:{self.debugging_port}"
        self.browser = await self._playwright.chromium.connect_over_cdp(endpoint)
        context = self.browser.contexts[0] if self.browser.contexts else await self.browser.new_context()
        self.page = context.pages[0] if context.pages else await context.new_page()
        if "accounts.spotify.com" in self.page.url or "login" in self.page.url:
            raise RuntimeError("Sign in to Spotify in the Chrome session first.")
        self.connected = True

    async def playlist_name(self, playlist_url: str) -> str | None:
        page = self._require_page()
        await page.goto(playlist_url, wait_until="domcontentloaded")
        heading = page.locator("h1").first
        try:
            await heading.wait_for(state="visible", timeout=10_000)
            value = (await heading.inner_text()).strip()
            return value or None
        except Exception:
            return None

    async def add_track(
        self,
        track_id: str,
        uri: str,
        playlist_name: str,
        *,
        allow_duplicate: bool = False,
    ) -> bool:
        self.last_error = None
        page = self._require_page()
        await page.goto(
            f"https://open.spotify.com/track/{track_id}?autoplay_ok=0",
            wait_until="commit",
        )
        await self._close_overlays(page)

        if not await self._click(
            page, SELECTORS["more_options"], first=True, timeout=20_000
        ):
            self.last_error = "Could not open the track options menu."
            print(self.last_error)
            return False
        if not await self._click(
            page, SELECTORS["add_to_playlist"], timeout=20_000
        ):
            self.last_error = "Could not open the playlist picker."
            print(self.last_error)
            return False

        search = page.locator(SELECTORS["playlist_search"]).first
        try:
            await search.wait_for(state="visible", timeout=5000)
        except Exception:
            search = page.locator(SELECTORS["playlist_search_fallback"]).first

        try:
            await search.fill(playlist_name, timeout=5000)
            await page.wait_for_timeout(1500)
        except Exception:
            pass

        if not await self._select_playlist(page, playlist_name):
            self.last_error = f"Playlist '{playlist_name}' was not found in the picker."
            print(self.last_error)
            return False

        try:
            await page.locator(SELECTORS["success_toast"]).first.wait_for(
                state="visible", timeout=8000
            )
            return True
        except Exception:
            return await self._handle_duplicate_dialog(page, allow_duplicate)

    async def _close_overlays(self, page: Page) -> None:
        labels = (
            "Allow all",
            "Accept all",
            "Confirm my choices",
            "Close",
            "Fechar",
            "Permitir todos",
            "Confirmar minhas escolhas",
        )
        for label in labels:
            button = page.get_by_role("button", name=label, exact=False).first
            try:
                if await button.is_visible(timeout=300):
                    await button.click(timeout=1000)
            except Exception:
                continue

    async def _select_playlist(self, page: Page, playlist_name: str) -> bool:
        rows = page.locator(SELECTORS["playlist_rows"])
        for attempt in range(40):
            for index in range(await rows.count()):
                row = rows.nth(index)
                try:
                    labels = {
                        line.strip().casefold()
                        for line in (await row.inner_text()).splitlines()
                        if line.strip()
                    }
                    if playlist_name.casefold() in labels:
                        await row.evaluate("element => element.click()")
                        return True
                except Exception:
                    continue
            if attempt < 39:
                await page.wait_for_timeout(500)
        return False

    async def _handle_duplicate_dialog(self, page: Page, allow_duplicate: bool) -> bool:
        dialog = page.locator(SELECTORS["already_added"]).first
        try:
            await dialog.wait_for(state="visible", timeout=5000)
        except Exception:
            self.last_error = "Spotify showed neither an add confirmation nor a duplicate prompt."
            return False

        if allow_duplicate:
            confirm_labels = (
                "Adicionar assim mesmo",
                "Adicionar mesmo assim",
                "Adicionar de qualquer forma",
                "Adicionar uma cópia",
                "Add anyway",
                "Add a copy",
                "Add duplicate",
            )
            for label in confirm_labels:
                confirm = page.get_by_role("button", name=label, exact=False).first
                try:
                    if await confirm.is_visible(timeout=700):
                        await confirm.click(timeout=1500)
                        return True
                except Exception:
                    continue

            duplicate_message = page.locator(SELECTORS["already_added"]).first
            dialog = duplicate_message.locator("xpath=ancestor::div[@role='dialog'][1]")
            for index in range(await dialog.locator("button").count()):
                button = dialog.locator("button").nth(index)
                try:
                    if not await button.is_visible(timeout=200):
                        continue
                    label = " ".join(
                        filter(
                            None,
                            [
                                (await button.inner_text()).strip(),
                                (await button.get_attribute("aria-label") or "").strip(),
                            ],
                        )
                    ).casefold()
                    if any(word in label for word in ("add", "adicionar")) and not any(
                        word in label for word in ("cancel", "cancelar", "close", "fechar")
                    ):
                        await button.click(timeout=1500)
                        return True
                except Exception:
                    continue
            self.last_error = "Spotify showed a duplicate prompt, but no add confirmation button was available."
            return False

        dismissed = False
        for label in ("Cancelar", "Cancel", "Fechar", "Close", "OK", "Entendi"):
            dismiss = page.get_by_role("button", name=label, exact=False).first
            try:
                if await dismiss.is_visible(timeout=300):
                    await dismiss.click()
                    dismissed = True
                    break
            except Exception:
                continue
        if not dismissed:
            self.last_error = "Spotify showed a duplicate prompt, but it could not be dismissed."
            return False
        return True

    async def _click(
        self,
        page: Page,
        selector: str,
        first: bool = False,
        timeout: int = 8000,
    ) -> bool:
        locator = page.locator(f"xpath={selector}")
        if first:
            locator = locator.first
        try:
            await locator.wait_for(state="visible", timeout=timeout)
            await locator.evaluate("element => element.click()")
            return True
        except Exception:
            return False

    def _require_page(self) -> Page:
        if self.page is None:
            raise RuntimeError("The Spotify browser session is not connected.")
        return self.page

    async def close(self) -> None:
        try:
            if self.browser is not None:
                await self.browser.close()
        finally:
            try:
                if self._playwright is not None:
                    await self._playwright.stop()
            finally:
                self.connected = False
