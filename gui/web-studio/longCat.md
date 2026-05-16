# wavespeed-ai/longcat-avatar 

> LongCat Avatar produces super-realistic, lip-synchronized long video generation with natural dynamics and consistent identity. Converts one photo &#43; audio into audio-driven talking or singing avatar videos (Image-to-Video), up to 2 minutes, 720p tier $0.40/5s. Ready-to-use REST API, no coldstarts, affordable pricing.


## Overview

- **Endpoint**: `https://api.wavespeed.ai/api/v3/wavespeed-ai/longcat-avatar`
- **Model ID**: `wavespeed-ai/longcat-avatar`
- **Category**: digital-human 
**Tags**: 



## API Information

This model can be used via our HTTP API or more conveniently via our client libraries.
See the input and output schema below, as well as the usage examples.


### Input Schema

The API accepts the following input parameters:

- **`image`** (`string`, _required_):
  The image for generating the output.

- **`audio`** (`string`, _required_):
  The audio for generating the output.

- **`prompt`** (`string`, _optional_):
  The positive prompt for the generation.

- **`resolution`** (`string`, _optional_):
  The resolution of the output video.
  - Default: `"480p"`
  - Options: "480p", "720p"

- **`seed`** (`integer`, _optional_):
  The random seed to use for the generation. -1 means a random seed will be used.
  - Default: `-1`




**Required Parameters Example**:

```json
{
  "audio": "",
  "image": ""
}
```


**Full Example**:

```json
{
  "audio": "",
  "image": "",
  "prompt": "",
  "resolution": "480p",
  "seed": -1
}
```


### Output Schema

The API returns the following output format:


- **`created_at`** (`string (date-time)`, _optional_):
  ISO timestamp of when the request was created (e.g., "2023-04-01T12:34:56.789Z").

- **`has_nsfw_contents`** (`array of boolean`, _optional_):
  Array of boolean values indicating NSFW detection for each output.

- **`id`** (`string`, _optional_):
  Unique identifier for the prediction, the ID of the prediction to get.

- **`model`** (`string`, _optional_):
  Model ID used for the prediction.

- **`outputs`** (`array of string`, _optional_):
  Array of URLs to the generated content (empty when status is not completed).

- **`status`** (`string`, _optional_):
  Status of the task: created, processing, completed, or failed.

- **`urls`** (`object`, _optional_):
  Object containing related API endpoints.





**Example Response**:

```json
{
  "created_at": "",
  "has_nsfw_contents": [],
  "id": "",
  "model": "",
  "outputs": [],
  "status": "",
  "urls": {}
}
```


## Usage Examples

### cURL

```bash
curl --request POST \
  --url https://api.wavespeed.ai/api/v3/wavespeed-ai/longcat-avatar \
  --header "Authorization: Bearer ${WAVESPEED_API_KEY}" \
  --header "Content-Type: application/json" \
  --data '{
  "audio": "",
  "image": ""
}'
```

## Additional Resources

### Documentation

- [Model Playground](https://wavespeed.ai/models/wavespeed-ai/longcat-avatar)
- [API Documentation](https://wavespeed.ai/docs/docs-api/wavespeed-ai/longcat-avatar)
- [Blog](https://wavespeed.ai/blog)