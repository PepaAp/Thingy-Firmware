"""Offline Steam artwork URL/decoding and fallback tests."""
import io,json,unittest
from unittest.mock import patch
from PIL import Image
import config_server as api

class SteamArtwork(unittest.TestCase):
    def test_allowed_urls(self):
        for url in [
            "https://shared.steamstatic.com/store_item_assets/steam/apps/440/header.jpg",
            "https://cdn.cloudflare.steamstatic.com/steam/apps/440/library_600x900.jpg",
        ]:
            self.assertTrue(api.steam_asset_url(url,"440"))
        for url in ["http://shared.steamstatic.com/apps/440/a.jpg","https://shared.steamstatic.com.evil.example/apps/440/a.jpg",
                    "https://shared.steamstatic.com/apps/441/a.jpg","https://127.0.0.1/apps/440/a.jpg",
                    "https://shared.steamstatic.com:444/apps/440/a.jpg"]:
            self.assertFalse(api.steam_asset_url(url,"440"))
    def test_cover_and_fallback(self):
        buf=io.BytesIO();Image.new("RGB",(600,900),"red").save(buf,"JPEG");data=buf.getvalue()
        with patch.object(api,"steam_fetch",return_value=data) as fake:
            self.assertEqual(api.fetch_steam_art("440"),data)
            self.assertEqual(fake.call_count,1)
        header="https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/440/abc/header.jpg"
        def fetch(url,id,limit):
            if "library_600x900" in url:raise OSError("no image")
            if "appdetails" in url:return json.dumps({"440":{"data":{"header_image":header}}}).encode()
            self.assertEqual(url,header);return data
        with patch.object(api,"steam_fetch",side_effect=fetch):
            self.assertEqual(api.fetch_steam_art("440"),data)
        with patch.object(api,"steam_fetch",side_effect=OSError("offline")):
            with self.assertRaisesRegex(ValueError,"artwork unavailable"):api.fetch_steam_art("440")
        with self.assertRaises(ValueError):api.fetch_steam_art("440 -console")

if __name__=="__main__":unittest.main()
