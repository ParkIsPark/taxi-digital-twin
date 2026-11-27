using UnityEngine;

public sealed class TaxiCamera : MonoBehaviour
{
    [SerializeField] private Transform taxi;
    [SerializeField] private Vector3 offset = new Vector3(7f, 23f, -13f);

    private void Start()
    {
        transform.position = taxi.position + offset;
        transform.rotation = Quaternion.LookRotation(-offset);
    }

    private void LateUpdate()
    {
        float blend = 1f - Mathf.Exp(-5f * Time.deltaTime);
        transform.position = Vector3.Lerp(transform.position, taxi.position + offset, blend);
    }
}
